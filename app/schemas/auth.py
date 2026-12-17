"""DTO регистрации и входа (RegisterRequest, LoginRequest, TokenResponse в openapi.yaml)."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# bcrypt учитывает только первые 72 байта пароля — длиннее не принимаем
PASSWORD = Field(min_length=8, max_length=72)


class RegisterRequest(BaseModel):
    # extra="forbid": поле "role" в запросе отклоняется — роль при регистрации всегда DRIVER
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=255, examples=["driver@example.com"])
    phone: str = Field(pattern=r"^\+?[0-9]{10,15}$", examples=["+79991234567"])
    password: str = PASSWORD
    full_name: str = Field(min_length=1, max_length=150, examples=["Иван Петров"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int = Field(description="Срок действия токена в секундах")
