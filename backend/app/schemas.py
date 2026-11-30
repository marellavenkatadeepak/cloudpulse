from pydantic import BaseModel, Field, HttpUrl
class Thresholds(BaseModel):
    cpu: float = Field(85, ge=1, le=100)
    memory: float = Field(90, ge=1, le=100)
    disk: float = Field(90, ge=1, le=100)
class ServiceCheckRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    url: HttpUrl
