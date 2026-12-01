# Company-wide documents: admin uploads, everyone can list and search them.

import os
import shutil
import uuid

from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.orm import Session

from database.dependencies import get_db
from models.user import User
from models.document import Document
from utils.auth import get_current_user, require_admin
from services.document_processor import extract_text, chunk_text, ALLOWED_EXTS, TEXT_EXTS
from services.embedding_service import create_embeddings
from services.vector_store import add_documents, delete_document

router = APIRouter(prefix="/shared-documents", tags=["Shared documents"])


@router.post("/")
def upload_shared_document(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    original_name = os.path.basename(file.filename or "")
    ext = os.path.splitext(original_name)[1].lower()

    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail="Allowed types: PDF, TXT, MD, PNG, JPG")

    head = file.file.read(8)
    file.file.seek(0)
    signatures = {
        ".pdf": head.startswith(b"%PDF-"),
        ".png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": head.startswith(b"\xff\xd8\xff"),
        ".jpeg": head.startswith(b"\xff\xd8\xff"),
    }
    if ext in signatures and not signatures[ext]:
        raise HTTPException(status_code=400, detail=f"File is not a valid {ext[1:].upper()}")
    if ext in TEXT_EXTS and b"\x00" in head:
        raise HTTPException(status_code=400, detail="File is not a valid text file")

    os.makedirs("uploads", exist_ok=True)
    file_path = os.path.join("uploads", f"{uuid.uuid4().hex}{ext}")
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    document = None
    try:
        chunks = chunk_text(extract_text(file_path))
        if not chunks:
            raise ValueError("No text could be extracted from this file")
        embeddings = create_embeddings(chunks)

        document = Document(
            filename=original_name,
            file_path=file_path,
            user_id=admin.id,
            is_shared=True,
        )
        db.add(document)
        db.commit()
        db.refresh(document)

        add_documents(
            chunks=chunks,
            embeddings=embeddings,
            user_id="shared",          # the key idea: chunks belong to everyone
            filename=original_name,
            document_id=document.id,
        )
    except Exception as e:
        db.rollback()
        if document is not None and document.id is not None:
            delete_document(document.id)
            db.delete(document)
            db.commit()
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=422, detail=f"Upload failed: {e}")

    return {
        "message": "Shared document uploaded",
        "document_id": document.id,
        "filename": original_name,
        "number_of_chunks": len(chunks),
    }


@router.get("/")
def list_shared_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    docs = (
        db.query(Document)
        .filter(Document.is_shared == True)
        .order_by(Document.created_at.desc())
        .all()
    )
    return [{"id": d.id, "filename": d.filename, "created_at": d.created_at} for d in docs]


@router.delete("/{document_id}")
def delete_shared_document(
    document_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.is_shared == True)
        .first()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Shared document not found")

    delete_document(document_id)
    if os.path.exists(document.file_path):
        os.remove(document.file_path)
    db.delete(document)
    db.commit()
    return {"message": "Shared document deleted", "document_id": document_id}