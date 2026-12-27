"""Static checks only. This service never executes submitted content."""
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from analyzer import analyze
from request_limit import BodyLimit

app = FastAPI()
app.add_middleware(BodyLimit)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse({"detail": "Invalid scan request"}, status_code=422)


@app.post("/scan")
def scan(files: dict[str, str]):
    try:
        return analyze(files)
    except ValueError:
        raise HTTPException(422, "Invalid scan request") from None
