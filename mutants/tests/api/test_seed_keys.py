"""The seed's two kinds of API keys (booking-pentest BP-01).

Each test seeds its own throwaway database, so the shared test data is untouched.
"""

from __future__ import annotations

import stat
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, make_url, text

from app.config import Settings
from app.keys import hash_key
from app.seed import ADMIN_KEY, Keys, main, user_key


@pytest.fixture
def scratch_db(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    url = make_url(settings.database_url)
    name = f"seed_keys_{uuid.uuid4().hex[:12]}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    scratch = url.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", scratch)
    yield scratch
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


def stored_hashes(url: str) -> set[str]:
    engine = create_engine(url)
    with engine.connect() as conn:
        hashes = {row[0] for row in conn.execute(text("SELECT api_key_hash FROM users"))}
    engine.dispose()
    return hashes


def test_random_keys_are_unguessable_and_written_for_the_owner_only(
    scratch_db: str, tmp_path: Path
) -> None:
    keys_file = tmp_path / "keys.json"
    main(
        [
            "--events",
            "2",
            "--seats",
            "4",
            "--users",
            "5",
            "--random-keys",
            "--keys-file",
            str(keys_file),
        ]
    )

    keys = Keys.read(keys_file)
    issued = [keys.admin, keys.support, *keys.users.values()]
    assert len(set(issued)) == 7, "every key is different"
    assert all(len(k) >= 40 and not k.startswith("key-") for k in issued)
    assert stat.S_IMODE(keys_file.stat().st_mode) == 0o600, "only the owner can read the keys"

    hashes = stored_hashes(scratch_db)
    assert {hash_key(k) for k in issued} <= hashes, "each issued key works"
    guesses = [ADMIN_KEY, *(user_key(n) for n in range(1, 6))]
    assert not {hash_key(g) for g in guesses} & hashes, "no predictable key works"


def test_random_keys_differ_on_every_seed(scratch_db: str, tmp_path: Path) -> None:
    first, second = tmp_path / "1.json", tmp_path / "2.json"
    for path in (first, second):
        main(
            [
                "--events",
                "1",
                "--seats",
                "1",
                "--users",
                "2",
                "--random-keys",
                "--keys-file",
                str(path),
            ]
        )
    assert Keys.read(first).users[1] != Keys.read(second).users[1]


def test_demo_keys_only_when_asked_for(
    scratch_db: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    main(["--events", "1", "--seats", "1", "--users", "3", "--demo-keys"])

    hashes = stored_hashes(scratch_db)
    assert {hash_key(ADMIN_KEY), hash_key(user_key(1)), hash_key(user_key(3))} <= hashes
    assert not (tmp_path / "seed-keys.json").exists(), "demo keys are never written to a file"


def test_buyer_n_is_still_user_id_n_plus_1(scratch_db: str, tmp_path: Path) -> None:
    keys_file = tmp_path / "keys.json"
    main(
        [
            "--events",
            "1",
            "--seats",
            "1",
            "--users",
            "4",
            "--random-keys",
            "--keys-file",
            str(keys_file),
        ]
    )

    keys = Keys.read(keys_file)
    engine = create_engine(scratch_db)
    with engine.connect() as conn:
        for n in (1, 4):
            user_id = conn.execute(
                text("SELECT id FROM users WHERE api_key_hash = :h"), {"h": hash_key(keys.users[n])}
            ).scalar_one()
            assert user_id == n + 1
    engine.dispose()


def test_random_keys_unless_demo_keys_are_asked_for(
    scratch_db: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    main(["--events", "1", "--seats", "1", "--users", "2"])

    keys = Keys.read(tmp_path / "seed-keys.json")
    hashes = stored_hashes(scratch_db)
    assert hash_key(keys.users[1]) in hashes
    assert hash_key(user_key(1)) not in hashes and hash_key(ADMIN_KEY) not in hashes
