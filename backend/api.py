import os
import time
from functools import lru_cache
from pathlib import Path
from typing import Annotated, List, Literal, Optional

import httpx
import redis
from fastapi import Depends, FastAPI, HTTPException, Path as PathParam, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import store
from agent import RuleBasedModel, run_agent
from gemini_model import DEFAULT_MODEL, GeminiModel
from ratelimit import chat_rate_limit

LAT_LIMIT = 85.05112878   # Redis geo can't store latitudes beyond this

app = FastAPI(
    title="cab-matcher",
    version="0.2.0",
    description="Find the nearest drivers to a rider.",
)

# CORS: which web pages (origins) the browser may let call this API.
# The React dev server (Vite) runs on port 5173, a different origin from this API on port 8000.
ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "PUT", "POST", "DELETE"],
    allow_headers=["*"],
)

DriverId = Annotated[str, PathParam(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]


class Location(BaseModel):
    lat: float = Field(ge=-LAT_LIMIT, le=LAT_LIMIT, examples=[22.7196])
    lon: float = Field(ge=-180, le=180, examples=[75.8577])


class DriverLocation(Location):
    driver_id: str


class NearbyDriver(BaseModel):
    driver_id: str
    distance_km: float
    eta_min: Optional[float] = None     # only filled in when sort=eta


class NearestResponse(BaseModel):
    lat: float
    lon: float
    k: int
    found: int
    drivers: List[NearbyDriver]


class MapDriver(BaseModel):
    driver_id: str
    lat: float
    lon: float
    busy: bool = False


class DriversResponse(BaseModel):
    count: int
    drivers: List[MapDriver]


class Booking(BaseModel):
    booking_id: str
    driver_id: str
    status: str
    rider_lat: float
    rider_lon: float
    distance_km: float
    created_at: float
    eta_min: Optional[float] = None


BookingId = Annotated[str, PathParam(pattern=r"^[a-f0-9]{12}$")]


@app.middleware("http")
async def add_timing_header(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time-ms"] = f"{(time.perf_counter() - start) * 1000:.2f}"
    return response


@app.exception_handler(redis.exceptions.RedisError)
async def redis_error_handler(request: Request, exc: redis.exceptions.RedisError):
    return JSONResponse(status_code=503, content={"detail": "Data store unavailable"})


@app.get("/health")
def health():
    if not store.ping():
        raise HTTPException(status_code=503, detail="Redis is not reachable")
    return {"status": "ok"}


@app.put("/drivers/{driver_id}/location", response_model=DriverLocation)
def update_location(driver_id: DriverId, loc: Location):
    store.set_location(driver_id, loc.lat, loc.lon)
    return DriverLocation(driver_id=driver_id, lat=loc.lat, lon=loc.lon)


@app.get("/drivers", response_model=DriversResponse)
def drivers_in_circle(
    lat: Annotated[float, Query(ge=-LAT_LIMIT, le=LAT_LIMIT)],
    lon: Annotated[float, Query(ge=-180, le=180)],
    radius_km: Annotated[float, Query(gt=0, le=50)] = 3.0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 300,
):
    rows = store.within_radius(lat, lon, radius_km, limit)
    busy = store.busy_among(m for m, _, _ in rows)
    drivers = [MapDriver(driver_id=m, lat=la, lon=lo, busy=m in busy) for m, la, lo in rows]
    return DriversResponse(count=len(drivers), drivers=drivers)


@app.get("/drivers/{driver_id}", response_model=DriverLocation)
def get_driver(driver_id: DriverId):
    pos = store.get_location(driver_id)
    if pos is None:
        raise HTTPException(status_code=404, detail="Driver not found")
    lat, lon = pos
    return DriverLocation(driver_id=driver_id, lat=lat, lon=lon)


@app.delete("/drivers/{driver_id}", status_code=204)
def remove_driver(driver_id: DriverId):
    if not store.remove_driver(driver_id):
        raise HTTPException(status_code=404, detail="Driver not found")


@app.get("/nearest", response_model=NearestResponse)
def nearest(
    lat: Annotated[float, Query(ge=-LAT_LIMIT, le=LAT_LIMIT)],
    lon: Annotated[float, Query(ge=-180, le=180)],
    k: Annotated[int, Query(ge=1, le=50)] = 5,
    available_only: bool = True,
    sort: Literal["distance", "eta"] = "distance",
):
    if sort == "eta":
        drivers = [
            NearbyDriver(driver_id=m, distance_km=round(d, 3), eta_min=round(e, 1))
            for m, d, e in store.nearest_by_eta(lat, lon, k, available_only=available_only)
        ]
        return NearestResponse(lat=lat, lon=lon, k=k, found=len(drivers), drivers=drivers)
    results = store.nearest_available(lat, lon, k) if available_only else store.nearest(lat, lon, k)
    drivers = [NearbyDriver(driver_id=m, distance_km=round(d, 3)) for m, d in results]
    return NearestResponse(lat=lat, lon=lon, k=k, found=len(drivers), drivers=drivers)


@app.post("/bookings", response_model=Booking, status_code=201)
def create_booking(rider: Location, sort: Literal["distance", "eta"] = "distance"):
    booking = store.book(rider.lat, rider.lon, sort=sort)
    if booking is None:
        raise HTTPException(status_code=404, detail="No drivers available")
    return Booking(**store.get_booking(booking["booking_id"]))


@app.get("/bookings/{booking_id}", response_model=Booking)
def read_booking(booking_id: BookingId):
    booking = store.get_booking(booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return Booking(**booking)


def _finish(booking_id, new_status):
    booking, changed = store.finish_booking(booking_id, new_status)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if not changed:
        raise HTTPException(status_code=409, detail=f"Booking is already {booking['status']}")
    return Booking(**booking)


@app.post("/bookings/{booking_id}/complete", response_model=Booking)
def complete_booking(booking_id: BookingId):
    return _finish(booking_id, "completed")


@app.post("/bookings/{booking_id}/cancel", response_model=Booking)
def cancel_booking(booking_id: BookingId):
    return _finish(booking_id, "cancelled")


# ---------------------------------------------------------------- chat with the agent (Day 11)

@lru_cache(maxsize=1)
def get_agent_model():
    """Gemini if GEMINI_API_KEY was set when the server started, otherwise the rule-based stand-in."""
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return GeminiModel(key, os.environ.get("GEMINI_MODEL", DEFAULT_MODEL))
    return RuleBasedModel()


def get_tool_client():
    """The agent calls this same API over HTTP, like any other client. Set CAB_API_URL if the port differs."""
    with httpx.Client(base_url=os.environ.get("CAB_API_URL", "http://127.0.0.1:8000"), timeout=5.0) as client:
        yield client


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class PendingBooking(BaseModel):
    lat: float
    lon: float


class ChatResponse(BaseModel):
    answer: str
    model: str                                   # which model answered, shown in the page
    trace: List[str]                             # what the agent did, step by step
    pending_booking: Optional[PendingBooking] = None


@app.post("/agent/chat", response_model=ChatResponse, dependencies=[Depends(chat_rate_limit)])
def agent_chat(req: ChatRequest, model=Depends(get_agent_model), tool_client=Depends(get_tool_client)):
    proposals = []

    def propose(tool_name, args):
        # The agent may only PROPOSE a booking. We never book here: the person has to click
        # Confirm in the page, which then calls POST /bookings itself.
        proposals.append(args)
        return False

    result = run_agent(req.message, model, tool_client, confirm=propose)
    label = getattr(model, "model", "rule-based")
    if proposals:
        return ChatResponse(
            answer="I can book the nearest free driver for that spot. Please confirm below.",
            model=label, trace=result.trace, pending_booking=PendingBooking(**proposals[0]),
        )
    return ChatResponse(answer=result.answer, model=label, trace=result.trace)


# The map page lives in backend/static/ and is served by this same server at /map/.
# Same address as the API, so the browser needs no special permission (CORS).
app.mount("/map", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="map")