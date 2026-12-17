"""Deterministic exposure reservation - serialize concurrent candidate approvals.

Two concurrent candidates must not both pass and jointly exceed max exposure
or max positions. This module provides an in-process lock + atomic reserve API.
Protocol is suitable for later Redis/DB-backed reservation.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Dict


@dataclass(slots=True)
class Reservation:
    """Held exposure reservation until commit or release."""

    reservation_id: str
    symbol: str
    notional: float
    positions_delta: int = 1


@dataclass(slots=True)
class ExposureReservationBook:
    """Thread-safe reservation book for open+pending exposure/position counts.

    Usage::

        ok, rid, rem = book.try_reserve(
            symbol=..., notional=..., open_positions=..., open_exposure=...,
            max_positions=2, max_exposure=250.0,
        )
        if not ok: reject EXPOSURE_RESERVATION_CONFLICT / MAX_*
        ...
        book.release(rid)   # on abort
        # or book.commit(rid) after fill (drops reservation; position now in portfolio)

    """

    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _reservations: Dict[str, Reservation] = field(default_factory=dict, repr=False)

    def pending_exposure(self) -> float:
        with self._lock:
            return float(sum(r.notional for r in self._reservations.values()))

    def pending_positions(self) -> int:
        with self._lock:
            return int(sum(r.positions_delta for r in self._reservations.values()))

    def try_reserve(
        self,
        *,
        symbol: str,
        notional: float,
        open_positions: int,
        open_exposure: float,
        max_positions: int,
        max_exposure: float,
        positions_delta: int = 1,
    ) -> tuple[bool, str | None, float, str]:
        """Atomically check limits including pending reservations and reserve.

        Returns (ok, reservation_id|None, remaining_exposure_after, reason_code).
        reason_code is "" on success, else MAX_POSITIONS / MAX_EXPOSURE /
        EXPOSURE_RESERVATION_CONFLICT.
        """
        notion = float(notional)
        if notion < 0:
            return False, None, 0.0, "INVALID_POSITION_STATE"
        with self._lock:
            pending_n = float(sum(r.notional for r in self._reservations.values()))
            pending_p = int(sum(r.positions_delta for r in self._reservations.values()))
            total_positions = int(open_positions) + pending_p + int(positions_delta)
            total_exposure = float(open_exposure) + pending_n + notion
            if total_positions > int(max_positions):
                # Distinguish hard count vs race with other reservations
                if int(open_positions) + int(positions_delta) > int(max_positions):
                    return False, None, max(0.0, float(max_exposure) - float(open_exposure) - pending_n), "MAX_POSITIONS"
                return False, None, max(0.0, float(max_exposure) - float(open_exposure) - pending_n), "EXPOSURE_RESERVATION_CONFLICT"
            if total_exposure > float(max_exposure) + 1e-9:
                if float(open_exposure) + notion > float(max_exposure) + 1e-9:
                    return False, None, max(0.0, float(max_exposure) - float(open_exposure) - pending_n), "MAX_EXPOSURE"
                return False, None, max(0.0, float(max_exposure) - float(open_exposure) - pending_n), "EXPOSURE_RESERVATION_CONFLICT"
            rid = uuid.uuid4().hex
            self._reservations[rid] = Reservation(
                reservation_id=rid,
                symbol=str(symbol),
                notional=notion,
                positions_delta=int(positions_delta),
            )
            remaining = max(0.0, float(max_exposure) - total_exposure)
            return True, rid, remaining, ""

    def release(self, reservation_id: str | None) -> None:
        if not reservation_id:
            return
        with self._lock:
            self._reservations.pop(str(reservation_id), None)

    def commit(self, reservation_id: str | None) -> None:
        """Drop reservation after the position is reflected in PortfolioState."""
        self.release(reservation_id)

    def clear(self) -> None:
        with self._lock:
            self._reservations.clear()


__all__ = ["ExposureReservationBook", "Reservation"]
