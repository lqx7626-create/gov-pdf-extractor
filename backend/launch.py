import sys
import webbrowser
import uvicorn
from app.main import create_app


class DesktopServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started and "--no-browser" not in sys.argv:
            webbrowser.open("http://127.0.0.1:18765/")


if __name__ == "__main__":
    DesktopServer(uvicorn.Config(create_app(), host="127.0.0.1", port=18765)).run()


