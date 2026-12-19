import time
from typing import Annotated, List

import redis
from fastapi import FastAPI, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import store

LAT_LIMIT = 85.05112878   # Redis geo can't store latitudes beyond this

app = FastAPI(
    title="cab-matcher",
    version="0.1.0",
    description="Find the nearest drivers to a rider.",
)

DriverId = Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]


class Location(BaseModel):
    lat: float = Field(ge=-LAT_LIMIT, le=LAT_LIMIT, examples=[22.7196])
    lon: float = Field(ge=-180, le=180, examples=[75.8577])


class DriverLocation(Location):
    driver_id: str


class NearbyDriver(BaseModel):
    driver_id: str
    distance_km: float


class NearestResponse(BaseModel):
    lat: float
    lon: float
    k: int
    found: int
    drivers: List[NearbyDriver]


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
):
    results = store.nearest(lat, lon, k)
    drivers = [NearbyDriver(driver_id=m, distance_km=round(d, 3)) for m, d in results]
    return NearestResponse(lat=lat, lon=lon, k=k, found=len(drivers), drivers=drivers)