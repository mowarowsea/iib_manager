from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import os
import db_handler
import batch_processor
import config
import argparse

app = FastAPI()
templates = Jinja2Templates(directory="templates")

# Make 'static' and 'Data' directories available
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

DATA_DIR = config.BASE_DATA_DIR
if os.path.exists(DATA_DIR):
    app.mount("/Data", StaticFiles(directory=DATA_DIR), name="data")

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    statistics = db_handler.get_statistics()
    return templates.TemplateResponse("index.html", {
        "request": request,
        "total": statistics.get("total"),
        "untagged": statistics.get("untagged"),
        "untagged_grid": statistics.get("untagged_grid"),
        "untagged_img": statistics.get("untagged_img"),
        "tagged_unsaved": statistics.get("tagged_unsaved"),
        "saved": statistics.get("saved"),
        "grids": statistics.get("grids"),
        "oldest_untagged": statistics.get("oldest_untagged")
    })

@app.get("/api/batch/preview")
async def preview_batch():
    data = batch_processor.get_preview()
    return JSONResponse(content={"grids": data})

@app.get("/api/batch/run")
async def run_batch():
    return StreamingResponse(batch_processor.run_batch_generator(), media_type="text/event-stream")

@app.post("/api/batch/delete")
async def delete_originals():
    res = batch_processor.delete_original_files()
    return JSONResponse(content=res)

@app.get("/api/gallery/{category}")
async def get_gallery(category: str, offset: int = 0, limit: int = 50):
    images = db_handler.get_gallery_images(category, offset, limit)
    return JSONResponse(content={"images": images, "has_more": len(images) == limit})

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="IIB Image Manager")
    parser.add_argument("--port", type=int, default=config.PORT, help="Port to run the server on")
    args = parser.parse_args()
    
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=args.port)