from enum import Enum
from flask import Flask, abort, request

app = Flask(__name__)
SESSION_TIMEOUT_MINUTES = 60          # FR-1
MIN_PASSWORD_LENGTH = 8               # FR-6
MIN_CREDITS = 30
MAX_CREDITS = 36


class BookingState(Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    APPROVED = "approved"


def require_role(*roles):
    if request.user.role not in roles:
        abort(403)


@app.post("/bookings")
def create_booking(data=None):
    require_role("student")
    credits = data["credits"]
    if credits < MIN_CREDITS:
        abort(400)
    if credits > MAX_CREDITS:
        abort(400)
    return {"state": BookingState.SUBMITTED.value}


@app.post("/bookings/<int:booking_id>/approve")
def approve_booking(booking_id):
    return {"state": BookingState.APPROVED.value}


def check_password(password):
    return len(password) >= MIN_PASSWORD_LENGTH


@app.delete("/admin/wipe")
def wipe_all():
    require_role("admin")
    return {}
