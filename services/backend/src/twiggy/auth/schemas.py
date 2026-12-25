from typing import Annotated

from pydantic import EmailStr, Field, SecretStr, field_validator

from twiggy.ingestion.validate import City, Profile, Record

Money = Annotated[int, Field(ge=0, le=2147483647)]


class Preferences(Profile):
    budget: Money | None = None


class Evaluator(Preferences):
    budget: Money


class Credentials(Record):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=256)

    @field_validator("password")
    @classmethod
    def check_password(cls, value):
        if not value.get_secret_value().strip():
            raise ValueError("Empty password")
        return value


class Signup(Credentials, Preferences):
    pass


class Token(Record):
    token: str


class Destination(Record):
    address_text: str = Field(max_length=500, pattern=r"^[^\x00-\x1f\x7f]+$")
    city: City
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    is_default: bool = False

    @field_validator("address_text")
    @classmethod
    def check_address(cls, value):
        if not value.strip():
            raise ValueError("Empty address")
        return value.strip()


class AddressView(Record):
    id: str
    address_text: str | None
    city: City
    lat: float
    lng: float
    simulated: bool
    is_default: bool
    version: int
