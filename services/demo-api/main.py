from fastapi import FastAPI

app = FastAPI(title="Ticketera - API Demo")

@app.get("/health")
def health():
    return {"status": "ok", "service": "demo-api"}
