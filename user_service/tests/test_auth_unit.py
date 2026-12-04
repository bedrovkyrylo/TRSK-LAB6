from app.auth import hash_password, verify_password


def test_hash_uses_argon2id():
    hashed = hash_password("StrongPass123")
    assert hashed.startswith("$argon2id$")
    assert "StrongPass123" not in hashed


def test_hash_is_salted():
    assert hash_password("StrongPass123") != hash_password("StrongPass123")


def test_verify_accepts_correct_password():
    hashed = hash_password("StrongPass123")
    assert verify_password("StrongPass123", hashed) is True


def test_verify_rejects_wrong_password():
    hashed = hash_password("StrongPass123")
    assert verify_password("wrong-password", hashed) is False


def test_verify_rejects_malformed_hash():
    assert verify_password("StrongPass123", "not-a-hash") is False
