def __getattr__(name: str):
    """Lazily expose RAGService so lightweight submodule imports avoid loading vector/gRPC DLLs."""
    if name == "RAGService":
        from app.rag.application.rag_service import RAGService
        return RAGService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["RAGService"]
