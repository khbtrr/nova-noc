import base64
import hashlib
import logging
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken
from app.config import settings

logger = logging.getLogger("nova.crypto")

FERNET_PREFIX = "gAAAAA"

WEAK_JWT_SECRETS = {
    "",
    "secret",
    "changeme",
    "your-jwt-secret-key-change-in-production",
    "ganti-dengan-jwt-secret-kuat-minimal-32-karakter",
}

WEAK_ADMIN_PASSWORDS = {
    "",
    "admin",
    "admin123",
    "password",
    "changeme",
    "ganti-password-admin-awal",
}


def is_valid_fernet_key(raw_key: Optional[str]) -> bool:
    if not raw_key or not isinstance(raw_key, str):
        return False
    candidate = raw_key.strip()
    if not candidate or candidate.startswith("ganti-"):
        return False
    try:
        Fernet(candidate.encode("utf-8"))
        return True
    except Exception:
        return False


def _derived_jwt_fernet_key(jwt_secret: Optional[str] = None) -> bytes:
    seed = (jwt_secret if jwt_secret is not None else settings.JWT_SECRET_KEY) or "nova-default-secret-salt"
    derived = hashlib.sha256(seed.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(derived)


def get_fernet_key() -> bytes:
    raw_fernet = getattr(settings, "FERNET_SECRET_KEY", "")
    if is_valid_fernet_key(raw_fernet):
        return raw_fernet.strip().encode("utf-8")

    if not settings.DEBUG:
        raise RuntimeError(
            "FERNET_SECRET_KEY wajib diisi dengan kunci Fernet 32-byte urlsafe base64 yang valid saat DEBUG=false."
        )

    return _derived_jwt_fernet_key()


def validate_production_secrets() -> None:
    if settings.DEBUG:
        return

    jwt_secret = (settings.JWT_SECRET_KEY or "").strip()
    if jwt_secret in WEAK_JWT_SECRETS or len(jwt_secret) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY tidak aman untuk produksi: gunakan nilai acak minimal 32 karakter."
        )

    if not is_valid_fernet_key(settings.FERNET_SECRET_KEY):
        raise RuntimeError(
            "FERNET_SECRET_KEY tidak valid atau kosong: hasilkan kunci dengan Fernet.generate_key() sebelum menjalankan mode produksi."
        )

    admin_pw = (settings.DEFAULT_ADMIN_PASSWORD or "").strip()
    if admin_pw in WEAK_ADMIN_PASSWORDS:
        raise RuntimeError(
            "DEFAULT_ADMIN_PASSWORD masih menggunakan nilai default/contoh. Ganti dengan password kuat sebelum menjalankan mode produksi."
        )


def is_encrypted(val: Optional[str]) -> bool:
    if not val or not isinstance(val, str):
        return False
    return val.startswith(FERNET_PREFIX) and len(val) >= 40


def can_decrypt_with_current_key(cipher_text: Optional[str]) -> bool:
    if not cipher_text or not is_encrypted(cipher_text):
        return False
    try:
        Fernet(get_fernet_key()).decrypt(cipher_text.encode("utf-8"))
        return True
    except Exception:
        return False


def decrypt_with_legacy_jwt_key(cipher_text: Optional[str], jwt_secret: Optional[str] = None) -> Optional[str]:
    # Legacy installations derived Fernet keys from JWT_SECRET_KEY before FERNET_SECRET_KEY was mandatory.
    if not cipher_text or not is_encrypted(cipher_text):
        return None
    try:
        legacy_fernet = Fernet(_derived_jwt_fernet_key(jwt_secret))
        return legacy_fernet.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None
    except Exception as e:
        logger.warning(f"Legacy key decryption error: {e}")
        return None


def encrypt_credential(plain_text: Optional[str]) -> Optional[str]:
    if not plain_text:
        return plain_text
    if is_encrypted(plain_text):
        return plain_text
    try:
        fernet = Fernet(get_fernet_key())
        return fernet.encrypt(plain_text.encode("utf-8")).decode("utf-8")
    except Exception as e:
        logger.error(f"Failed to encrypt credential: {e}")
        if not settings.DEBUG:
            raise
        return plain_text


def decrypt_credential(cipher_text: Optional[str]) -> Optional[str]:
    if not cipher_text:
        return cipher_text
    if not is_encrypted(cipher_text):
        return cipher_text
    try:
        fernet = Fernet(get_fernet_key())
        return fernet.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        legacy_plain = decrypt_with_legacy_jwt_key(cipher_text)
        if legacy_plain is not None:
            return legacy_plain
        logger.warning("InvalidToken encountered during credential decryption. Returning as-is.")
        return cipher_text
    except Exception as e:
        logger.error(f"Error decrypting credential: {e}")
        return cipher_text


async def migrate_device_credentials(db) -> int:
    from sqlalchemy.future import select
    from app.models.device import Device

    dev_res = await db.execute(select(Device))
    devices = dev_res.scalars().all()
    migrated_count = 0

    for dev in devices:
        updated = False
        for attr in ("password", "snmp_community"):
            val = getattr(dev, attr, None)
            if not val:
                continue
            if not is_encrypted(val):
                setattr(dev, attr, encrypt_credential(val))
                updated = True
            elif not can_decrypt_with_current_key(val):
                legacy_plain = decrypt_with_legacy_jwt_key(val)
                if legacy_plain is not None:
                    setattr(dev, attr, encrypt_credential(legacy_plain))
                    updated = True
        if updated:
            migrated_count += 1

    if migrated_count > 0:
        await db.commit()
        logger.info(f"Fernet: Migrated credentials for {migrated_count} devices to active encryption key.")

    return migrated_count
