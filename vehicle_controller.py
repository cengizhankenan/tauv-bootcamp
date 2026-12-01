"""MAVLink vehicle controller for ArduSub (connect, heartbeat, mode, arm/disarm)."""

from __future__ import annotations

import argparse
import time
from typing import Dict, Optional

from pymavlink import mavutil


class VehicleController:
    """Controls an ArduSub/MAVLink vehicle over a MAVLink connection."""

    MODE_ALIASES: Dict[str, str] = {
        "depthold": "ALT_HOLD",
        "depth_hold": "ALT_HOLD",
        "depth-hold": "ALT_HOLD",
        "alt_hold": "ALT_HOLD",
        "stabilized": "STABILIZE",
        "stabilize": "STABILIZE",
        "manual": "MANUAL",
    }

    def __init__(
        self,
        connection_string: str = "udpin:0.0.0.0:14550",
        source_system: int = 255,
        source_component: int = 0,
    ) -> None:
        """Initialize the controller with a MAVLink connection string."""
        self.connection_string = connection_string
        self.source_system = source_system
        self.source_component = source_component
        self.master: Optional[mavutil.mavfile] = None

    def connect(self, timeout: float = 15.0) -> None:
        """Open the MAVLink connection and wait for the vehicle heartbeat."""
        self.master = mavutil.mavlink_connection(
            self.connection_string,
            source_system=self.source_system,
            source_component=self.source_component,
        )
        hb = self.master.wait_heartbeat(timeout=timeout)
        if hb is None:
            raise TimeoutError(
                f"Timed out waiting for heartbeat on {self.connection_string}"
            )

    def _require_connection(self) -> mavutil.mavfile:
        if self.master is None:
            raise RuntimeError("Vehicle is not connected. Call connect() first.")
        return self.master

    def send_heartbeat(self) -> None:
        """Send a GCS heartbeat message to the vehicle."""
        master = self._require_connection()
        master.mav.heartbeat_send(
            mavutil.mavlink.MAV_TYPE_GCS,
            mavutil.mavlink.MAV_AUTOPILOT_INVALID,
            0,
            0,
            0,
        )

    def set_mode(self, mode: str, timeout: float = 5.0) -> str:
        """Switch the vehicle flight mode (supports depthold, stabilized, manual)."""
        master = self._require_connection()
        key = mode.strip().lower()
        target_mode = self.MODE_ALIASES.get(key, mode.strip().upper())

        mode_mapping = master.mode_mapping()
        if not mode_mapping or target_mode not in mode_mapping:
            available = sorted(mode_mapping.keys()) if mode_mapping else []
            raise ValueError(
                f"Unsupported mode '{mode}' (resolved to '{target_mode}'). "
                f"Available modes: {available}"
            )

        mode_id = mode_mapping[target_mode]
        master.set_mode(mode_id)

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ack = master.recv_match(type="COMMAND_ACK", blocking=True, timeout=0.5)
            if ack and ack.command == mavutil.mavlink.MAV_CMD_DO_SET_MODE:
                if ack.result == mavutil.mavlink.MAV_RESULT_ACCEPTED:
                    return target_mode
                raise RuntimeError(
                    f"Mode change to '{target_mode}' rejected (result={ack.result})"
                )

        raise TimeoutError(f"Timed out waiting for mode '{target_mode}' ACK")

    def arm(self, timeout: float = 10.0) -> None:
        """Arm the vehicle motors and wait until armed."""
        master = self._require_connection()
        master.arducopter_arm()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            master.recv_match(type="HEARTBEAT", blocking=True, timeout=0.5)
            if master.motors_armed():
                return
        raise TimeoutError("Timed out waiting for vehicle to arm")

    def disarm(self, timeout: float = 10.0) -> None:
        """Disarm the vehicle motors and wait until disarmed."""
        master = self._require_connection()
        master.arducopter_disarm()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            master.recv_match(type="HEARTBEAT", blocking=True, timeout=0.5)
            if not master.motors_armed():
                return
        raise TimeoutError("Timed out waiting for vehicle to disarm")

    def close(self) -> None:
        """Close the MAVLink connection if open."""
        if self.master is not None:
            self.master.close()
            self.master = None

    def __enter__(self) -> "VehicleController":
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Test VehicleController against ArduSub.")
    parser.add_argument(
        "--connect",
        default="udpin:0.0.0.0:14550",
        help="MAVLink connection string (default: udpin:0.0.0.0:14550)",
    )
    args = parser.parse_args()

    with VehicleController(args.connect) as vehicle:
        print(f"Connected (sysid={vehicle.master.target_system})")
        vehicle.send_heartbeat()
        print("Heartbeat sent")

        for mode in ("stabilized", "depthold", "manual"):
            resolved = vehicle.set_mode(mode)
            print(f"Mode set: {mode} -> {resolved}")
            time.sleep(0.5)

        vehicle.arm()
        print("Vehicle armed")
        time.sleep(1.0)
        vehicle.disarm()
        print("Vehicle disarmed")


if __name__ == "__main__":
    main()
