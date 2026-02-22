#!/usr/bin/env python3
"""
Пример учебного Bitcoin-like майнера с «лотерейным» перебором nonce.

Важно:
- Это демонстрационный код для лабораторных экспериментов.
- Он не подключается к реальному Bitcoin mainnet/Stratum-серверу.
- Вместо последовательного перебора nonce используется псевдослучайный порядок,
  чтобы слабое устройство тоже иногда могло «угадать» удачный nonce раньше.
"""

from __future__ import annotations

import hashlib
import json
import random
import socket
import time
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class WorkTemplate:
    """Шаблон задачи от сервера."""

    job_id: str
    header_prefix_hex: str
    target_hex: str


class LotteryNonceMiner:
    """Майнер, который отправляет проверенные nonce в случайном порядке."""

    def __init__(
        self,
        server_host: str,
        server_port: int,
        wallet_id: str,
        rng_seed: Optional[int] = None,
        batch_size: int = 20_000,
        report_every: int = 1_000,
    ) -> None:
        self.server_host = server_host
        self.server_port = server_port
        self.wallet_id = wallet_id
        self.batch_size = batch_size
        self.report_every = report_every
        self.rng = random.Random(rng_seed)

    @staticmethod
    def _double_sha256(raw: bytes) -> bytes:
        return hashlib.sha256(hashlib.sha256(raw).digest()).digest()

    @staticmethod
    def _to_little_endian_u32(value: int) -> bytes:
        return value.to_bytes(4, byteorder="little", signed=False)

    def _request_work(self, sock: socket.socket) -> WorkTemplate:
        req = {
            "action": "get_work",
            "wallet": self.wallet_id,
            "mode": "lottery_nonce",
        }
        sock.sendall((json.dumps(req) + "\n").encode("utf-8"))
        response = sock.recv(8192).decode("utf-8").strip()
        payload = json.loads(response)

        return WorkTemplate(
            job_id=payload["job_id"],
            header_prefix_hex=payload["header_prefix_hex"],
            target_hex=payload["target_hex"],
        )

    def _submit_share(self, sock: socket.socket, job: WorkTemplate, nonce: int, hash_hex: str) -> None:
        submission = {
            "action": "submit_share",
            "job_id": job.job_id,
            "wallet": self.wallet_id,
            "nonce": nonce,
            "hash": hash_hex,
        }
        sock.sendall((json.dumps(submission) + "\n").encode("utf-8"))

    def mine_once(self, sock: socket.socket) -> Optional[tuple[int, str]]:
        """
        Ищет валидный nonce для одной задачи.

        Ключевая идея:
        - nonce не увеличивается как 0,1,2,3...
        - nonce выбирается случайно из диапазона uint32,
          что имитирует «лотерею» для слабого оборудования.
        """
        job = self._request_work(sock)

        header_prefix = bytes.fromhex(job.header_prefix_hex)
        target_int = int(job.target_hex, 16)

        attempts = 0
        seen: set[int] = set()

        while len(seen) < self.batch_size:
            nonce = self.rng.randrange(0, 2**32)
            if nonce in seen:
                continue
            seen.add(nonce)

            attempts += 1
            header = header_prefix + self._to_little_endian_u32(nonce)
            digest = self._double_sha256(header)
            hash_int = int.from_bytes(digest, byteorder="big", signed=False)

            if attempts % self.report_every == 0:
                print(f"[job={job.job_id}] попыток: {attempts}, уникальных nonce: {len(seen)}")

            if hash_int <= target_int:
                hash_hex = digest.hex()
                self._submit_share(sock, job, nonce, hash_hex)
                print(f"[FOUND] job={job.job_id}, nonce={nonce}, hash={hash_hex}")
                return nonce, hash_hex

        print(f"[MISS] job={job.job_id}: валидный nonce не найден за {self.batch_size} попыток")
        return None

    def run(self, sleep_between_jobs: float = 0.2) -> None:
        with socket.create_connection((self.server_host, self.server_port), timeout=10) as sock:
            print(f"Подключено к {self.server_host}:{self.server_port}, wallet={self.wallet_id}")
            while True:
                try:
                    self.mine_once(sock)
                    time.sleep(sleep_between_jobs)
                except (socket.timeout, json.JSONDecodeError, KeyError) as exc:
                    print(f"Ошибка протокола/сети: {exc}; переподключение через 2 сек")
                    time.sleep(2)
                    break


def main() -> None:
    """
    Для быстрого запуска под тестовый пул:
      python random_nonce_miner.py
    """
    miner = LotteryNonceMiner(
        server_host="127.0.0.1",
        server_port=3333,
        wallet_id="demo-wallet-001",
        rng_seed=None,  # None = новый случайный seed каждый запуск
        batch_size=50_000,
        report_every=5_000,
    )
    miner.run(sleep_between_jobs=0.1)


if __name__ == "__main__":
    main()
