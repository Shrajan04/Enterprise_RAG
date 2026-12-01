# Enterprise Multimodal RAG Platform

Upload PDFs, text, markdown and images, then chat with them and get answers with source citations.

## Features
- JWT login, per-user documents
- PDF, TXT, MD, PNG/JPG upload (scanned pages read with Gemini vision)
- Hybrid search (BM25 + vector, RRF) with ChromaDB
- LangGraph agent, follow-up questions, refusal when unsure
- React UI: login, documents, chat

## Stack
FastAPI, PostgreSQL, SQLAlchemy, PyMuPDF, LangChain, MiniLM embeddings, ChromaDB, Gemini, React

## Run backend
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   (then fill in real values)
uvicorn main:app --reload

## Run frontend
cd frontend
npm install
npm run dev

## Tests
python -m pytest