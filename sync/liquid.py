"""Local data for the Liquid Plasma cards. No network requests."""

import configparser
import datetime as dt
import getpass
import os
import socket
import time
from pathlib import Path


def gpu_sample():
    for path in Path("/sys/class/drm").glob("card*/device/gpu_busy_percent"):
        try:
            return int(path.read_text()), None
        except (OSError, ValueError):
            continue
    for path in Path("/sys/class/drm").glob("card*/gt/gt0/rc6_residency_ms"):
        try:
            return None, int(path.read_text())
        except (OSError, ValueError):
            continue
    return None, None


def desktop_sample(document):
    cpu = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    memory = {line.split(":")[0]: int(line.split()[1])
              for line in Path("/proc/meminfo").read_text().splitlines()}
    network = [line.partition(":") for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
    counters = {name.strip(): list(map(int, fields.split())) for name, _, fields in network
                if name.strip() != "lo"}
    physical = [row for name, row in counters.items() if (Path("/sys/class/net") / name / "device").exists()]
    counters = physical or list(counters.values())
    gpu, gpu_idle_ms = gpu_sample()
    config = configparser.ConfigParser(interpolation=None)
    home = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    try:
        config.read(home / "liquid-plasma-weather.ini")
    except configparser.Error:
        config.clear()
    weather = config["Liquid%20Plasma%20Weather"] if config.has_section("Liquid%20Plasma%20Weather") else {}
    now = dt.datetime.now()
    upcoming = []
    for start, end, lesson in document.schedule_window(now):
        label = f"{start:%H:%M} – {end:%H:%M}"
        if start.date() != now.date():
            label = f"{start:%d.%m}  {label}"
        upcoming.append({"title": lesson["subject"], "time": label,
                         "starts": int(start.timestamp() * 1000), "ends": int(end.timestamp() * 1000)})
    try:
        weather_age = time.time() - float(weather.get("observed", 0)) / 1000
    except ValueError:
        weather_age = float("inf")
    if not 0 <= weather_age <= 7200:
        weather = {}
    return {
        "stamp": time.monotonic(), "cpuTotal": sum(cpu), "cpuIdle": cpu[3] + cpu[4],
        "ram": 100 * (1 - memory["MemAvailable"] / memory["MemTotal"]), "gpu": gpu,
        "gpuIdleMs": gpu_idle_ms,
        "rx": sum(row[0] for row in counters), "tx": sum(row[8] for row in counters),
        "place": weather.get("place"), "condition": weather.get("condition"),
        "temperature": weather.get("temperature"), "weatherIcon": weather.get("symbol"),
        "prompt": f"{getpass.getuser()}@{socket.gethostname()}:~",
        "upcoming": upcoming,
        "tasksDue": len(document.agenda(now.date().isoformat())),
    }
