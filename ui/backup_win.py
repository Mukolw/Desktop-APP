import subprocess, configparser
from PyQt5 import sip
from PyQt5.QtWidgets import (
    QFileDialog,
    QVBoxLayout,
    QMessageBox,
    QFileDialog,
    QPushButton,
    QDialog,
)
from PyQt5.QtCore import QThread, pyqtSignal, QObject
from ui.workers import RestoreWorker


class BackupWorker(QObject):
    finished = pyqtSignal()
    error = pyqtSignal(str)
    success = pyqtSignal()

    def __init__(self, db_config, file_path):
        super().__init__()
        self.db_config = db_config
        self.file_path = file_path

    def run(self):
        try:
            db = self.db_config

            command = [
                "mysqldump",
                "-h",
                db["host"],
                "-P",
                str(db["port"]),
                "-u",
                db["user"],
                f"-p{db['password']}",
                db["database"],
            ]

            with open(self.file_path, "w", encoding="utf-8") as f:
                subprocess.run(
                    command, stdout=f, stderr=subprocess.PIPE, text=True, check=True
                )

            self.success.emit()

        except subprocess.CalledProcessError as e:
            self.error.emit(e.stderr)

        except Exception as e:
            self.error.emit(str(e))

        finally:
            self.finished.emit()


class BackupWindow(QDialog):
    def __init__(self, parent=None, db_config=None):
        super().__init__(parent)
        self.db_config = db_config  # ✅ store active DB config
        self.setWindowTitle("Database Backup/Import")
        self.setFixedSize(400, 200)

        layout = QVBoxLayout()

        self.backup_btn = QPushButton("Backup (.sql)")
        self.backup_btn.clicked.connect(self.create_backup)

        self.import_btn = QPushButton("Restore (.sql)")
        self.import_btn.clicked.connect(self.import_backup)

        self.backup_btn.setStyleSheet("""
            QPushButton {
                background-color: #4169E1;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 10px 18px;
                font-size: 13px;
                font-weight: bold;
            }

            QPushButton:hover {
                background-color: #3157c9;
            }

            QPushButton:pressed {
                background-color: #2447a8;
            }

            QPushButton:disabled {
                background-color: #b0b0b0;
                color: #f0f0f0;
            }
        """)

        layout.addWidget(self.backup_btn)
        layout.addWidget(self.import_btn)
        self.setLayout(layout)

    def create_backup(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save Backup", "sacco_backup.sql", "SQL Files (*.sql)"
        )

        if not file_path:
            return
        print(self.db_config)
        self.run_backup(file_path)

    def import_backup(self):

        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Backup File", "", "SQL Files (*.sql)"
        )

        if not file_path:
            return

        confirm = QMessageBox.critical(
            self,
            "DANGER",
            "This will REPLACE ALL DATA.\nMake sure you have a backup.",
            QMessageBox.Ok,
        )

        if confirm == QMessageBox.No:
            return
        self.create_backup()
        self.run_restore(file_path)

    def run_backup(self, file_path):
        self.thread = QThread()
        self.worker = BackupWorker(self.db_config, file_path)

        self.worker.moveToThread(self.thread)

        # Start work
        self.thread.started.connect(self.worker.run)

        # Handle results
        self.worker.success.connect(self.on_backup_success)
        self.worker.error.connect(self.on_backup_error)

        # Cleanup
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

        self.backup_btn.setEnabled(False)  # optional

    def run_restore(self, file_path):
        self.thread = QThread()
        self.worker = RestoreWorker(self.db_config, file_path)

        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)

        self.worker.success.connect(self.on_restore_success)
        self.worker.error.connect(self.on_restore_error)

        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

        self.import_btn.setEnabled(False)

    def on_backup_success(self):
        QMessageBox.information(self, "Success", "Backup created successfully!")
        self.backup_btn.setEnabled(True)

    def on_backup_error(self, message):
        QMessageBox.critical(self, "Backup Error", message)
        self.backup_btn.setEnabled(True)

    def load_db_config(self):
        config = configparser.ConfigParser()
        config.read("db_config.ini")

        return {
            "host": config.get("mysql", "host"),
            "user": config.get("mysql", "user"),
            "password": config.get("mysql", "password"),
            "port": config.get("mysql", "port"),
        }

    def on_restore_success(self):
        QMessageBox.information(self, "Success", "Database restored successfully!")
        self.import_btn.setEnabled(True)

    def on_restore_error(self, message):
        QMessageBox.critical(self, "Restore Error", message)
        self.import_btn.setEnabled(True)
