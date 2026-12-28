from __future__ import annotations
import csv, math, sys, time, traceback
from collections import deque
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

VID, PID = 0x0783, 0x5725
CHANNELS = 8
CHANNEL_COLORS = ["#54D6FF", "#FFB454", "#9BE564", "#FF6B8A",
                  "#B99AFF", "#FFE36E", "#5CE0C1", "#F28CFF"]

class AcquisitionWorker(QtCore.QObject):
    data_ready = QtCore.Signal(object)
    status = QtCore.Signal(str)
    failed = QtCore.Signal(str)
    finished = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self._stop = False
        self.device = None

    @QtCore.Slot()
    def run(self):
        try:
            # PyUSB is explicitly pointed at the bundled libusb-package backend.
            import usb.core
            import usb.util
            import usb.backend.libusb1
            import libusb_package
            backend = usb.backend.libusb1.get_backend(
                find_library=libusb_package.find_library
            )
            dev = usb.core.find(idVendor=VID, idProduct=PID, backend=backend)
            if dev is None:
                raise RuntimeError(
                    "No se encontró el Hantek 1008C (USB VID_0783 / PID_5725). "
                    "Comprueba el cable y que Windows lo muestre como HANTEK1008."
                )

            from vendor.hantek1008 import Hantek1008
            self.device = Hantek1008(active_channels=list(range(CHANNELS)))
            self.status.emit("Dispositivo encontrado. Abriendo comunicación USB…")
            self.device.connect()
            self.status.emit("Inicializando el Hantek y obteniendo offsets de calibración…")
            self.device.init()
            self.status.emit("Adquisición iniciada: 8 canales.")
            stream = self.device.request_samples_roll_mode(sampling_rate=440, mode="volt")
            for frame in stream:
                if self._stop:
                    break
                # frame maps zero-based channel IDs to voltage arrays.
                clean = {}
                for ch, values in frame.items():
                    clean[int(ch)] = np.asarray(values, dtype=np.float64)
                self.data_ready.emit(clean)
        except Exception as exc:
            details = f"{type(exc).__name__}: {exc}"
            self.failed.emit(details)
        finally:
            try:
                if self.device is not None:
                    self.device.close()
            except Exception:
                pass
            self.finished.emit()

    def stop(self):
        self._stop = True


class ScopeWindow(QtWidgets.QMainWindow):
    stop_requested = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("HantekScope | 1008C")
        self.resize(1440, 900)
        self.setMinimumSize(1050, 680)
        self.thread = None
        self.worker = None
        self.connected = False
        self.recording = False
        self.csv_file = None
        self.csv_writer = None
        self.buffers = {i: deque(maxlen=2400) for i in range(CHANNELS)}
        self.visible = {i: True for i in range(CHANNELS)}
        self._build_ui()
        self._apply_theme()
        self._set_status("Listo. Conecta el Hantek 1008C por USB y pulsa CONECTAR.")

    def _build_ui(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        outer = QtWidgets.QVBoxLayout(central)
        outer.setContentsMargins(16, 14, 16, 12)
        outer.setSpacing(10)

        header = QtWidgets.QHBoxLayout()
        brand = QtWidgets.QVBoxLayout()
        title = QtWidgets.QLabel("HANTEK<span style='color:#4bd5e8'>SCOPE</span>")
        title.setTextFormat(QtCore.Qt.TextFormat.RichText)
        title.setObjectName("brand")
        subtitle = QtWidgets.QLabel("1008C  /  DIGITAL ACQUISITION")
        subtitle.setObjectName("muted")
        brand.addWidget(title); brand.addWidget(subtitle)
        header.addLayout(brand); header.addStretch()

        self.device_label = QtWidgets.QLabel("●  DISPOSITIVO DESCONECTADO")
        self.device_label.setObjectName("device")
        header.addWidget(self.device_label)
        self.connect_btn = QtWidgets.QPushButton("CONECTAR")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.clicked.connect(self.toggle_connection)
        header.addWidget(self.connect_btn)
        self.record_btn = QtWidgets.QPushButton("GRABAR CSV")
        self.record_btn.setEnabled(False)
        self.record_btn.clicked.connect(self.toggle_recording)
        header.addWidget(self.record_btn)
        outer.addLayout(header)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)

        left = QtWidgets.QVBoxLayout()
        left.setSpacing(8)
        ch_title = QtWidgets.QLabel("CANALES")
        ch_title.setObjectName("section")
        left.addWidget(ch_title)
        self.channel_checks = []
        for i in range(CHANNELS):
            cb = QtWidgets.QCheckBox(f"CH {i+1:02d}")
            cb.setChecked(True)
            cb.setStyleSheet(f"QCheckBox {{ color: {CHANNEL_COLORS[i]}; font-weight:700; }}")
            cb.toggled.connect(lambda checked, channel=i: self.set_channel_visible(channel, checked))
            self.channel_checks.append(cb)
            left.addWidget(cb)
        left.addSpacing(18)
        left.addWidget(QtWidgets.QLabel("ADQUISICIÓN"), 0)
        self.rate_label = QtWidgets.QLabel("440 muestras/s/canal\nModo continuo (ROLL)")
        self.rate_label.setObjectName("muted")
        left.addWidget(self.rate_label)
        left.addStretch()
        left_panel = QtWidgets.QWidget()
        left_panel.setLayout(left)
        left_panel.setFixedWidth(150)
        body.addWidget(left_panel)

        right = QtWidgets.QVBoxLayout()
        self.plot = pg.PlotWidget()
        self.plot.setBackground("#0b1119")
        self.plot.showGrid(x=True, y=True, alpha=0.22)
        self.plot.setLabel("left", "Voltaje", units="V")
        self.plot.setLabel("bottom", "Muestras recientes")
        self.plot.addLegend(offset=(12, 10))
        self.plot.getAxis("left").setTextPen("#9fb0c3")
        self.plot.getAxis("bottom").setTextPen("#9fb0c3")
        self.plot.getAxis("left").setPen("#425064")
        self.plot.getAxis("bottom").setPen("#425064")
        self.curves = {}
        for i in range(CHANNELS):
            self.curves[i] = self.plot.plot(
                pen=pg.mkPen(CHANNEL_COLORS[i], width=1.6),
                name=f"CH{i+1}"
            )
        right.addWidget(self.plot, 1)

        metrics = QtWidgets.QGridLayout()
        metrics.setHorizontalSpacing(8)
        metrics.setVerticalSpacing(8)
        self.metric_labels = {}
        for i in range(CHANNELS):
            card = QtWidgets.QFrame()
            card.setObjectName("metricCard")
            lay = QtWidgets.QVBoxLayout(card)
            lay.setContentsMargins(10, 8, 10, 8)
            name = QtWidgets.QLabel(f"CH {i+1:02d}")
            name.setStyleSheet(f"color:{CHANNEL_COLORS[i]};font-weight:800;")
            value = QtWidgets.QLabel("Sin datos")
            value.setObjectName("metricValue")
            lay.addWidget(name); lay.addWidget(value)
            metrics.addWidget(card, i//4, i%4)
            self.metric_labels[i] = value
        right.addLayout(metrics)
        body.addLayout(right, 1)

        footer = QtWidgets.QHBoxLayout()
        self.status_label = QtWidgets.QLabel("Preparado")
        self.status_label.setObjectName("muted")
        footer.addWidget(self.status_label, 1)
        self.footer_right = QtWidgets.QLabel("HANTEK 1008C  •  8 ANALOG INPUTS")
        self.footer_right.setObjectName("muted")
        footer.addWidget(self.footer_right)
        outer.addLayout(footer)

    def _apply_theme(self):
        self.setStyleSheet("""
        QMainWindow,QWidget { background:#101722; color:#e7edf5; font-family:'Segoe UI'; font-size:10pt; }
        QLabel#brand { font-size:23pt; font-weight:900; letter-spacing:1px; }
        QLabel#muted { color:#8495a9; font-size:9pt; }
        QLabel#section { color:#a8b8ca; font-weight:800; letter-spacing:1px; }
        QLabel#device { color:#f0bd63; font-weight:700; padding:8px 12px; background:#202b38; border-radius:6px; }
        QPushButton { background:#253244; color:#e9f0f7; border:1px solid #3a4b60; border-radius:6px; padding:9px 14px; font-weight:700; }
        QPushButton:hover { background:#30445b; }
        QPushButton:disabled { color:#647386; background:#1a2430; }
        QPushButton#primary { background:#087f91; border:1px solid #18a8ba; color:white; }
        QPushButton#primary:hover { background:#0998aa; }
        QCheckBox { padding:7px 4px; spacing:10px; }
        QFrame#metricCard { background:#172230; border:1px solid #29394b; border-radius:7px; }
        QLabel#metricValue { color:#e7edf5; font-size:10pt; font-weight:700; }
        """)
        self.plot.getPlotItem().getViewBox().setBorder(pg.mkPen("#26374a"))

    def _set_status(self, message):
        self.status_label.setText(message)

    def set_channel_visible(self, channel, visible):
        self.visible[channel] = visible
        self.curves[channel].setVisible(visible)

    @QtCore.Slot()
    def toggle_connection(self):
        if self.thread and self.thread.isRunning():
            self.worker.stop()
            self.connect_btn.setEnabled(False)
            self._set_status("Deteniendo adquisición…")
            return
        self.connect_btn.setEnabled(False)
        self.connect_btn.setText("CONECTANDO…")
        self._set_status("Buscando Hantek 1008C…")
        self.thread = QtCore.QThread(self)
        self.worker = AcquisitionWorker()
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.data_ready.connect(self.on_data)
        self.worker.status.connect(self._set_status)
        self.worker.failed.connect(self.on_error)
        self.worker.finished.connect(self.on_worker_finished)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()

    @QtCore.Slot(object)
    def on_data(self, frame):
        for ch, values in frame.items():
            if ch not in self.buffers:
                continue
            self.buffers[ch].extend(values.tolist())
            data = np.asarray(self.buffers[ch], dtype=float)
            self.curves[ch].setData(np.arange(len(data)), data)
            if len(data) > 4:
                vpp = float(np.max(data) - np.min(data))
                rms = float(np.sqrt(np.mean(np.square(data))))
                self.metric_labels[ch].setText(f"Vpp {vpp:.4g} V   |   RMS {rms:.4g} V")
        if self.recording and self.csv_writer:
            row = {"timestamp": time.time()}
            for ch in range(CHANNELS):
                vals = frame.get(ch, [])
                row[f"CH{ch+1}"] = ";".join(f"{float(v):.8g}" for v in vals)
            self.csv_writer.writerow(row)

    @QtCore.Slot(str)
    def on_error(self, message):
        self._set_status("Error de adquisición: " + message)
        QtWidgets.QMessageBox.warning(
            self, "No se pudo iniciar el Hantek",
            message + "\n\nEl programa original y su controlador no se han modificado. "
            "Si Windows mantiene el dispositivo ligado al driver Hantek, PyUSB puede no "
            "tener acceso directo; el siguiente paso será elegir el método de acceso compatible."
        )

    @QtCore.Slot()
    def on_worker_finished(self):
        self.connected = False
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText("CONECTAR")
        self.device_label.setText("●  DISPOSITIVO DESCONECTADO")
        self.device_label.setStyleSheet("color:#f0bd63;")
        self.record_btn.setEnabled(False)
        self._set_status("Adquisición detenida.")

    def toggle_recording(self):
        if not self.recording:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Guardar captura CSV",
                str(Path.home() / "HantekScope_capture.csv"), "CSV (*.csv)")
            if not path:
                return
            self.csv_file = open(path, "w", newline="", encoding="utf-8-sig")
            fields = ["timestamp"] + [f"CH{i+1}" for i in range(CHANNELS)]
            self.csv_writer = csv.DictWriter(self.csv_file, fieldnames=fields)
            self.csv_writer.writeheader()
            self.recording = True
            self.record_btn.setText("DETENER CSV")
            self._set_status(f"Grabando: {path}")
        else:
            self.recording = False
            if self.csv_file:
                self.csv_file.close()
            self.csv_file = None
            self.csv_writer = None
            self.record_btn.setText("GRABAR CSV")
            self._set_status("Grabación CSV guardada.")

    def closeEvent(self, event):
        if self.worker:
            self.worker.stop()
        if self.csv_file:
            self.csv_file.close()
        event.accept()


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("HantekScope")
    pg.setConfigOptions(antialias=True, foreground="#dbe6f2")
    window = ScopeWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
