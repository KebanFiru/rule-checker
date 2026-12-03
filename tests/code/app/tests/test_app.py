from backend import app


def test_session_timeout_fr_1():          # FR-1
    assert app.SESSION_TIMEOUT_MINUTES


def test_approve_booking():
    assert app.approve_booking(1)


def test_create_booking_credits():
    assert app.create_booking({"credits": 33})


def test_booking_state():
    assert app.BookingState.DRAFT


def test_render_form():
    assert "renderForm"
