from app.auth import create_token


def headers(user_id: str = "test-user") -> dict:
    return {"Authorization": f"Bearer {create_token(user_id)}"}
