"""Use only from the trusted login/logout handlers after verifying the bank session."""

from uuid import UUID


def activate(store, owner: UUID, sid: UUID, lifetime_seconds: int):
    if not store.set(
        f"chat:{{{owner}}}:live:{sid}", str(owner), ex=lifetime_seconds, nx=True
    ):
        raise ValueError("Use a fresh session")


def revoke(store, owner: UUID, sid: UUID):
    store.delete(f"chat:{{{owner}}}:live:{sid}", f"chat:{{{owner}}}:context:{sid}")
