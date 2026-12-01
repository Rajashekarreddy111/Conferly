import os
import mimetypes
import logging
from bson import ObjectId
from fastapi import APIRouter, UploadFile, File, HTTPException, status
from fastapi.responses import StreamingResponse
from app.database.connection import get_gridfs
from app.services.cloudinary_service import (
    upload_image_to_cloudinary,
    upload_pdf_to_cloudinary,
    validate_image_file,
    validate_pdf_file,
    is_cloudinary_configured,
)

router = APIRouter(prefix="/upload", tags=["Upload"])
logger = logging.getLogger("conferly.upload")

UPLOAD_DIR = os.path.join(os.getcwd(), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


async def _fallback_store_file(contents: bytes, filename: str, content_type: str) -> str:
    """Stores a file into GridFS with local disk fallback and returns file_id."""
    try:
        gridfs = get_gridfs()
        grid_in = gridfs.open_upload_stream(filename, metadata={"contentType": content_type})
        await grid_in.write(contents)
        await grid_in.close()
        return str(grid_in._id)
    except Exception:
        import uuid
        file_id = f"local_{uuid.uuid4().hex}"
        local_path = os.path.join(UPLOAD_DIR, f"{file_id}_{filename}")
        with open(local_path, "wb") as f:
            f.write(contents)
        return file_id


@router.post("/screenshot")
async def upload_screenshot(
    proof: UploadFile = File(None),
    file: UploadFile = File(None)
):
    upload = proof or file
    if not upload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file uploaded. Expected 'proof' or 'file' form-data field."
        )

    filename = upload.filename or "proof_screenshot.png"
    contents = await upload.read()
    validate_image_file(filename, len(contents))

    # Try uploading to Cloudinary
    if is_cloudinary_configured():
        try:
            cloud_res = await upload_image_to_cloudinary(contents, filename)
            return {
                "fileUrl": cloud_res["secure_url"],
                "fileName": filename,
                "publicId": cloud_res["public_id"],
            }
        except Exception as e:
            logger.warning("Cloudinary screenshot upload failed, falling back to local/GridFS: %s", e)

    content_type = upload.content_type or mimetypes.guess_type(filename)[0] or "image/png"
    file_id = await _fallback_store_file(contents, filename, content_type)
    file_url = f"/api/upload/file/{file_id}"
    return {
        "fileUrl": file_url,
        "fileName": filename,
        "publicId": file_id,
    }


@router.post("/base-paper")
async def upload_base_paper_pdf(
    paper: UploadFile = File(None),
    file: UploadFile = File(None)
):
    upload = paper or file
    if not upload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No PDF file uploaded. Expected 'paper' or 'file' form-data field."
        )

    filename = upload.filename or "base_paper.pdf"
    contents = await upload.read()
    validate_pdf_file(filename, len(contents), contents)

    # Try uploading to Cloudinary
    if is_cloudinary_configured():
        try:
            cloud_res = await upload_pdf_to_cloudinary(contents, filename, folder="conferly/base_papers")
            return {
                "fileUrl": cloud_res["secure_url"],
                "fileName": filename,
                "publicId": cloud_res["public_id"],
                "resourceType": cloud_res.get("resource_type", "image"),
            }
        except Exception as e:
            logger.warning("Cloudinary PDF upload failed, falling back to local/GridFS: %s", e)

    file_id = await _fallback_store_file(contents, filename, "application/pdf")
    file_url = f"/api/upload/file/{file_id}"
    return {
        "fileUrl": file_url,
        "fileName": filename,
        "publicId": file_id,
        "resourceType": "local",
    }


@router.get("/file/{file_id}")
async def get_uploaded_file(file_id: str):
    if file_id.startswith("local_"):
        matches = [f for f in os.listdir(UPLOAD_DIR) if f.startswith(file_id)]
        if not matches:
            raise HTTPException(status_code=404, detail="File not found")
        local_path = os.path.join(UPLOAD_DIR, matches[0])
        guessed_type, _ = mimetypes.guess_type(local_path)
        media_type = guessed_type or "image/png"
        headers = {"Content-Disposition": f'inline; filename="{matches[0]}"'}
        def iterfile():
            with open(local_path, mode="rb") as file_like:
                yield from file_like
        return StreamingResponse(iterfile(), media_type=media_type, headers=headers)

    try:
        obj_id = ObjectId(file_id)
        gridfs = get_gridfs()
        grid_out = await gridfs.open_download_stream(obj_id)
        content_type = grid_out.metadata.get("contentType", "image/png") if grid_out.metadata else "image/png"
        fname = grid_out.filename or "document"
        headers = {"Content-Disposition": f'inline; filename="{fname}"'}

        async def file_streamer():
            while chunk := await grid_out.readchunk():
                yield chunk

        return StreamingResponse(file_streamer(), media_type=content_type, headers=headers)
    except Exception:
        raise HTTPException(status_code=404, detail="File not found or invalid file id")
