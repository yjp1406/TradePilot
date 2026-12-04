import random

class DemoMarketDataProvider:
    async def get_ltp(self, symbol):
        base = {"NIFTY":25000.0, "BANKNIFTY":56000.0, "SENSEX":80000.0, "RELIANCE":1400.0, "TCS":3200.0,
                "INFY":1500.0, "HDFCBANK":1750.0, "ICICIBANK":1400.0}.get(symbol, 1000.0)
        return round(base + random.uniform(-5, 5), 2)

class DhanMarketDataProvider:
    # Implement the current Dhan REST/WebSocket protocol here.
    # Keep Dhan credentials on the server only.
    def __init__(self, client_id=None, access_token=None):
        self.client_id = client_id
        self.access_token = access_token
    async def get_ltp(self, symbol):
        raise NotImplementedError("Implement the current Dhan market-data integration.")

class PriceBroadcaster:
    def __init__(self): self.clients=set()
    async def connect(self, ws):
        await ws.accept(); self.clients.add(ws)
    def disconnect(self, ws): self.clients.discard(ws)
    async def publish(self, payload):
        dead=[]
        for ws in self.clients:
            try: await ws.send_json(payload)
            except Exception: dead.append(ws)
        for ws in dead: self.disconnect(ws)

broadcaster=PriceBroadcaster()