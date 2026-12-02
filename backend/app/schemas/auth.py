from typing import Literal

from pydantic import BaseModel, EmailStr, Field

Role = Literal["admin", "viewer"]


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., description="Email pengguna")
    password: str = Field(..., max_length=256, description="Password pengguna")


class LoginResponse(BaseModel):
    status: str = "success"
    access_token: str
    token_type: str = "bearer"
    role: Role


class LogoutResponse(BaseModel):
    status: str = "success"
    message: str = "Logout berhasil."


class MeData(BaseModel):
    id: int
    email: EmailStr
    role: Role


class MeResponse(BaseModel):
    status: str = "success"
    data: MeData


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, description="Minimal 8 karakter")


class UserItem(BaseModel):
    id: int
    email: EmailStr
    role: Role
    is_active: bool
    pending: bool = False


class UsersResponse(BaseModel):
    status: str = "success"
    data: list[UserItem]


class UserResponse(BaseModel):
    status: str = "success"
    data: UserItem


class CreateUserRequest(BaseModel):
    email: EmailStr
    # Kosong = akun hanya bisa masuk lewat Google (password acak yang tidak diketahui siapa pun)
    password: str | None = Field(None, min_length=8)
    role: Role = "viewer"


class UpdateUserRequest(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
