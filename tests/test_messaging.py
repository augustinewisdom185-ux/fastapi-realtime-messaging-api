import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from app.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_messaging.db"

engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})

@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

@pytest.fixture(autouse=True)
def setup_and_teardown_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("test_messaging.db"):
        os.remove("test_messaging.db")

client = TestClient(app)

def create_and_login(username: str, email: str, password: str = "StrongPass123"):
    reg = client.post(
        "/api/v1/users/register",
        json={"username": username, "email": email, "password": password},
    )
    assert reg.status_code == 201
    user_data = reg.json()

    login = client.post(
        "/api/v1/users/login",
        data={"username": email, "password": password},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    return user_data, {"Authorization": f"Bearer {token}"}

def test_full_messaging_and_security_flow():
    # 1. Register & login three users
    alice, alice_headers = create_and_login("alice", "alice@example.com")
    bob, bob_headers = create_and_login("bob", "bob@example.com")
    eve, eve_headers = create_and_login("eve", "eve@example.com")

    # 2. Alice sends a message to Bob
    send_res = client.post(
        "/api/v1/messages/",
        json={"receiver_id": bob["id"], "content": "Hello Bob, real-time test!"},
        headers=alice_headers,
    )
    assert send_res.status_code == 201
    msg = send_res.json()
    conv_id = msg["conversation_id"]
    msg_id = msg["id"]

    # 3. Bob views his conversations and reads the message
    convs_res = client.get("/api/v1/messages/conversations", headers=bob_headers)
    assert convs_res.status_code == 200
    assert len(convs_res.json()) == 1

    thread_res = client.get(
        f"/api/v1/messages/conversations/{conv_id}", headers=bob_headers
    )
    assert thread_res.status_code == 200
    assert thread_res.json()[0]["content"] == "Hello Bob, real-time test!"

    # 4. IDOR Security Check: Eve tries to read Alice & Bob's private chat -> 403
    intruder_res = client.get(
        f"/api/v1/messages/conversations/{conv_id}", headers=eve_headers
    )
    assert intruder_res.status_code == 403

    # 5. Bob marks message as read -> 200
    read_res = client.patch(f"/api/v1/messages/{msg_id}/read", headers=bob_headers)
    assert read_res.status_code == 200
    assert read_res.json()["is_read"] is True

    # 6. Bob tries to delete Alice's message -> 403; Alice deletes it -> 204
    bad_del = client.delete(f"/api/v1/messages/{msg_id}", headers=bob_headers)
    assert bad_del.status_code == 403

    good_del = client.delete(f"/api/v1/messages/{msg_id}", headers=alice_headers)
    assert good_del.status_code == 204
