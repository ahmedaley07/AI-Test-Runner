"""Locust script for big load tests (500+ users), e.g. on a free cloud VM.

The built-in load engine handles 50-250 users on a laptop. For more:

    pip install locust
    locust -f load/locustfile.py --host https://your-practice-site.example \
           --users 500 --spawn-rate 50 --run-time 5m --headless --csv results

Set TARGET_PATH to the page under test (default "/login").
Types of test: load (steady users), spike (--spawn-rate equal to --users), stress (raise --users until errors grow).
"""
import os

from locust import HttpUser, between, task

TARGET_PATH = os.getenv("TARGET_PATH", "/login")


class WebsiteUser(HttpUser):
    wait_time = between(0.5, 1.5)

    @task(3)
    def target_page(self):
        self.client.get(TARGET_PATH, name=TARGET_PATH)

    @task(1)
    def home(self):
        self.client.get("/", name="/")
