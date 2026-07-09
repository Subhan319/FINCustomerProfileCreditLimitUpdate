"""Database connection helper for notebook and scripts.

Usage:
    from db_connection import get_connection
    conn = get_connection()  # reads credentials from environment if not provided

You can pass explicit parameters or set these environment variables:
    DB_USER, DB_PASSWORD, DB_DSN, DB_CONFIG_DIR, DB_WALLET_LOCATION, DB_WALLET_PASSWORD
"""
import os
import oracledb


def get_connection(user=None,
                   password=None,
                   dsn=None,
                   config_dir=None,
                   wallet_location=None,
                   wallet_password=None):
    """Return a new oracledb connection using the provided args or environment variables.

    Example:
        conn = get_connection(user="ADPERP", password="...", dsn="adpd3atpdb01_high", config_dir=r"C:/.../ATP_DEV3_WALLET14APR2026_1")
    """
    user = user or os.environ.get("DB_USER")
    password = password or os.environ.get("DB_PASSWORD")
    dsn = dsn or os.environ.get("DB_DSN")
    config_dir = config_dir or os.environ.get("DB_CONFIG_DIR")
    wallet_location = wallet_location or os.environ.get("DB_WALLET_LOCATION")
    wallet_password = wallet_password or os.environ.get("DB_WALLET_PASSWORD")

    if not all([user, password, dsn]):
        raise ValueError("DB user, password and dsn must be provided either as arguments or environment variables")

    return oracledb.connect(
        user=user,
        password=password,
        dsn=dsn,
        config_dir=config_dir,
        wallet_location=wallet_location,
        wallet_password=wallet_password,
    )


# Default connection parameters (moved from notebook)
DEFAULT_DB_PARAMS = {
    "user": "ADPERP",
    "password": "Chi931P29#2023",
    "dsn": "adpd3atpdb01_high",
    "config_dir": r"C:\\Users\\muhammad.ali\\OneDrive - AD Ports Group\\Desktop\\Subhan\\ADPC\\Fusion\\ATP DataBase\\Wallet\\ATP_DEV3_WALLET14APR2026_1",
    "wallet_location": r"C:\\Users\\muhammad.ali\\OneDrive - AD Ports Group\\Desktop\\Subhan\\ADPC\\Fusion\\ATP DataBase\\Wallet\\ATP_DEV3_WALLET14APR2026_1",
    "wallet_password": "Ocid252oDXB@3Adp",
}


def get_default_connection():
    """Convenience wrapper that returns a connection using the default parameters."""
    return get_connection(**DEFAULT_DB_PARAMS)
