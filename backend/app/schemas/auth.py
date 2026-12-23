from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: RoleOut
    # Bisa masuk dengan sandi lokal: menentukan apakah menu "Ganti sandi" ditampilkan.
    local_login: bool = False
    # Sudah menyelesaikan atau melewati tur navigator.
    tour_done: bool = False


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    # Panjang lebih menentukan kekuatan sandi daripada aturan campuran huruf/angka (NIST SP 800-63B).
    new_password: str = Field(min_length=10, max_length=128)
