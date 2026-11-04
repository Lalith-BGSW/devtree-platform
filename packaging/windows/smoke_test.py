from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def stop_process(process) -> None:
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, check=True)
        else:
            process.terminate()
        process.wait(timeout=15)


def synthetic_workbook() -> bytes:
    import openpyxl
    from app.schema import KNOWN_COLUMNS

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Database"
    columns = {}
    for column, (label, definition) in enumerate(KNOWN_COLUMNS.items(), 1):
        sheet.cell(2, column, definition.entity or "Parameter Class")
        sheet.cell(3, column, label)
        columns[label] = column
    for row, (pin, interface, group, signal, direction, function) in enumerate([
        (10, "GPIO", "USB20_0", "CPU_USB20_0_CTRL_1V8:USB0_OC_B", "0: IN", 0),
        (11, "GPIO", "USB20_0", "CPU_USB20_0_CTRL_1V8:USB0_PWR_EN", "1: OUT", 0),
        (20, "HSUART_QUP13", "Bluetooth", "CPU_BT_UART_TX", "1: OUT", 1),
        (21, "HSUART_QUP13", "Bluetooth", "CPU_BT_UART_RX", "0: IN", 1),
        (22, "I2C_QUP2", "Camera", "CAM_I2C_SDA", "1: OUT", 2),
        (23, "I2C_QUP2", "Camera", "CAM_I2C_SCL", "1: OUT", 2),
    ], 4):
        values = {
            "SA8155SIP Ball Name (SA8155P)": f"GPIO_{pin}",
            "SA8155SIP Ball ID (SA8155P)": f"X{pin:03d}",
            "Power Domain (SA8155P)": "VDD_1P8",
            "RegSetting1 (PinMux01)": f"TLMM_GPIO_CFG{pin}(5:2)={function}",
            "PinMuxed Name (CCS20)": f"GPIO{pin}",
            "Selected Interface (CCS20)": interface,
            "Interface Group (CCS20)": group,
            "Gen5 Signal Name (CCS20)": signal,
            "Direction (CCS20)": direction,
            "IO_GPIO_PULL (CCS20)": "0: NO_PULL",
            "IO_DRV_STRENGTH (CCS20)": "1: DRV_4_MA",
            "ResetValue (CCS20)": "0: low",
        }
        for label, value in values.items():
            sheet.cell(row, columns[label], value)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path, nargs="?")
    args = parser.parse_args()
    command = [str(args.executable.resolve())] if args.executable else [sys.executable, str(Path(__file__).with_name("launcher.py"))]
    workbook = synthetic_workbook()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with tempfile.TemporaryDirectory(prefix="devtree-package-test-") as temporary:
        data = Path(temporary) / "user data"
        environment = dict(os.environ, PINMUX_NO_DOTENV="1", LLM_FEATURES="", SCHEMA_REGISTRY_PATH=str(data / "confirmed_schemas.json"))
        for key in ("LLM_API_KEY", "FARM_API_KEY", "LLM_DEPLOYMENT", "FARM_DEPLOYMENT_NAME"):
            environment.pop(key, None)
        occupied = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        occupied_port = occupied.getsockname()[1]
        lines = queue.Queue()
        output = []

        def capture(process):
            for line in process.stdout:
                output.append(line.rstrip())
                lines.put(line)

        def start():
            process = subprocess.Popen(command + ["--no-browser", "--port", str(occupied_port), "--data-dir", str(data)],
                                       cwd=temporary, env=environment, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            threading.Thread(target=capture, args=(process,), daemon=True).start()
            deadline = time.monotonic() + 60
            url = None
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Launcher exited: " + "\n".join(output))
                try:
                    line = lines.get(timeout=0.25)
                except queue.Empty:
                    continue
                match = re.search(r"Devtree Platform: (http://127\.0\.0\.1:\d+)", line)
                if match:
                    url = match.group(1)
                    break
            if not url:
                stop_process(process)
                raise RuntimeError("Launcher URL not printed: " + "\n".join(output))
            assert not url.endswith(f":{occupied_port}"), "Occupied-port fallback did not run"
            while time.monotonic() < deadline:
                try:
                    with opener.open(url + "/api/health", timeout=1) as response:
                        assert json.load(response) == {"status": "ok"}
                        return process, url
                except OSError:
                    if process.poll() is not None:
                        break
                    threading.Event().wait(0.1)
            stop_process(process)
            raise RuntimeError("Server not ready: " + "\n".join(output))

        def request(url, path, body=None, content_type=None):
            headers = {"Content-Type": content_type} if content_type else {}
            with opener.open(urllib.request.Request(url + path, data=body, headers=headers), timeout=60) as response:
                raw = response.read()
                return json.loads(raw) if "application/json" in response.headers.get("Content-Type", "") else raw.decode()

        process = None
        try:
            process, url = start()
            html = request(url, "/")
            assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', html)
            assert assets, "Frontend assets missing from index.html"
            for asset in assets:
                assert request(url, asset), f"Empty frontend asset: {asset}"
            print("PASS frontend HTML, JavaScript and CSS; localhost occupied-port fallback")
            for family in ("eth", "spi", "uart", "i2c"):
                assert request(url, f"/api/{family}-tool/families")["families"]
            boundary = "devtree-package-test-boundary"
            body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"synthetic.xlsx\"\r\n"
                    "Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n").encode()
            body += workbook + f"\r\n--{boundary}--\r\n".encode()
            uploaded = request(url, "/api/workbook/upload", body, f"multipart/form-data; boundary={boundary}")
            workbook_id = uploaded["workbook_id"]
            assert list((data / "uploads").glob("*.xlsx")), "Upload was not saved to the user data directory"
            request(url, f"/api/workbook/{workbook_id}/build", b"")
            generated = request(url, "/api/generate-dts", json.dumps({"workbook_id": workbook_id, "project": "CCS20", "query": "all"}).encode(), "application/json")
            assert "gpio10" in generated["dts_text"], "Jinja2 generation missing the synthetic pin"
            assert "gpio10" in request(url, f"/api/download-dts/{workbook_id}/CCS20")
            for peripheral in ("usb", "eth", "spi", "uart", "i2c"):
                action = "update-or-generate" if peripheral == "usb" else "generate"
                result = request(url, f"/api/workbook/{workbook_id}/{peripheral}-tool/{action}",
                                 urllib.parse.urlencode({"project": "CCS20"}).encode(), "application/x-www-form-urlencoded")
                assert "report_text" in result, peripheral
                if peripheral == "usb":
                    assert "gpio10" in result["out_text"]
            assert list((data / "cache").glob("*.pkl")), "Workbook cache missing"
            assert (data / "logs" / "devtree.log").exists(), "Log file missing"
            print("PASS upload, build, Jinja2 DTS generation, download and five peripheral engines")
            stop_process(process)
            process, url = start()
            recovered = request(url, f"/api/workbook/{workbook_id}/projects")
            assert recovered, "Session recovery failed"
            assert "gpio10" in request(url, f"/api/download-dts/{workbook_id}/CCS20")
            print("PASS restart recovery from persisted upload; no customer data or AI credentials used")
        except Exception:
            print("\n".join(output), file=sys.stderr)
            raise
        finally:
            occupied.close()
            if process:
                stop_process(process)


if __name__ == "__main__":
    main()