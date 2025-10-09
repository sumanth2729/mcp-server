import os
from fastapi import FastAPI, UploadFile, File, Query, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware  # ADD THIS
from azure.storage.blob import BlobServiceClient, generate_blob_sas, BlobSasPermissions
from datetime import datetime, timedelta
import uvicorn
from dotenv import load_dotenv

# -----------------------------
# Load environment variables
# -----------------------------
load_dotenv()

AZURE_CONNECTION_STRING = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
AZURE_CONTAINER = os.getenv("AZURE_STORAGE_CONTAINER", "testcontainer")
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", 8080))

app = FastAPI(title="Azure Blob MCP Server")

# ADD CORS MIDDLEWARE - THIS IS THE FIX!
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

# -----------------------------
# Initialize Blob client
# -----------------------------
try:
    blob_service_client = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
    container_client = blob_service_client.get_container_client(AZURE_CONTAINER)
    try:
        container_client.create_container()
    except Exception:
        pass
except Exception as e:
    raise RuntimeError(f"Failed to connect to Azure Blob Storage: {e}")

# -----------------------------
# Basic Blob Operations
# -----------------------------
@app.get("/list_blobs")
def list_blobs():
    try:
        blobs = [b.name for b in container_client.list_blobs()]
        return {"blobs": blobs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/upload_blob/{blob_name}")
def upload_blob(blob_name: str, file: UploadFile = File(...)):
    try:
        blob_client = container_client.get_blob_client(blob_name)
        blob_client.upload_blob(file.file, overwrite=True)
        return {"status": f"Uploaded {blob_name}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/download_blob/{blob_name}")
def download_blob(blob_name: str):
    try:
        blob_client = container_client.get_blob_client(blob_name)
        download_stream = blob_client.download_blob()
        return StreamingResponse(
            download_stream.chunks(),
            media_type="application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename={blob_name}"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/delete_blob/{blob_name}")
def delete_blob(blob_name: str):
    try:
        blob_client = container_client.get_blob_client(blob_name)
        blob_client.delete_blob()
        return {"status": f"Deleted {blob_name}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/blob_properties/{blob_name}")
def blob_properties(blob_name: str):
    try:
        blob_client = container_client.get_blob_client(blob_name)
        props = blob_client.get_blob_properties()
        return {
            "name": blob_name,
            "size": props.size,
            "last_modified": props.last_modified.isoformat(),
            "content_type": props.content_settings.content_type
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# -----------------------------
# Container Operations
# -----------------------------
@app.get("/list_containers")
def list_containers():
    try:
        containers = [c.name for c in blob_service_client.list_containers()]
        return {"containers": containers}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/create_container/{container_name}")
def create_container(container_name: str):
    try:
        blob_service_client.create_container(container_name)
        return {"status": f"Created container {container_name}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/delete_container/{container_name}")
def delete_container(container_name: str):
    try:
        blob_service_client.delete_container(container_name)
        return {"status": f"Deleted container {container_name}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# -----------------------------
# Advanced Blob Operations
# -----------------------------
@app.post("/copy_blob/{source}/{destination}")
def copy_blob(source: str, destination: str):
    try:
        source_blob = container_client.get_blob_client(source)
        dest_blob = container_client.get_blob_client(destination)
        dest_blob.start_copy_from_url(source_blob.url)
        return {"status": f"Copied {source} to {destination}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/move_blob/{source}/{destination}")
def move_blob(source: str, destination: str):
    try:
        copy_blob(source, destination)
        delete_blob(source)
        return {"status": f"Moved {source} to {destination}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/rename_blob/{old_name}/{new_name}")
def rename_blob(old_name: str, new_name: str):
    try:
        copy_blob(old_name, new_name)
        delete_blob(old_name)
        return {"status": f"Renamed {old_name} to {new_name}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/generate_sas/{blob_name}")
def generate_sas(blob_name: str, expiry: int = Query(3600)):
    try:
        account_key = AZURE_CONNECTION_STRING.split("AccountKey=")[1].split(";")[0]
        sas_token = generate_blob_sas(
            account_name=blob_service_client.account_name,
            container_name=AZURE_CONTAINER,
            blob_name=blob_name,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.utcnow() + timedelta(seconds=expiry)
        )
        url = f"https://{blob_service_client.account_name}.blob.core.windows.net/{AZURE_CONTAINER}/{blob_name}?{sas_token}"
        return {"sas_url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# -----------------------------
# Search / Filtering
# -----------------------------
@app.get("/search_blobs")
def search_blobs(prefix: str = ""):
    try:
        blobs = [b.name for b in container_client.list_blobs(name_starts_with=prefix)]
        return {"blobs": blobs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/list_large_blobs")
def list_large_blobs(size: int = 10_000_000):
    try:
        blobs = [b.name for b in container_client.list_blobs() if b.size >= size]
        return {"blobs": blobs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/list_recent_blobs")
def list_recent_blobs(days: int = 7):
    try:
        cutoff = datetime.utcnow() - timedelta(days=days)
        blobs = [b.name for b in container_client.list_blobs() if b.last_modified >= cutoff]
        return {"blobs": blobs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/", include_in_schema=False)
def root():
    return {"message": "✅ Azure Blob FastAPI server is running."}

# -----------------------------
# Run server
# -----------------------------
if __name__ == "__main__":
    print(f"🚀 Running on http://{HOST}:{PORT}")
    uvicorn.run(app, host=HOST, port=PORT)
