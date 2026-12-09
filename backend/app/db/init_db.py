from sqlalchemy import text

from app.db import models  # noqa: F401
from app.db.session import Base, engine


def init_db() -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))

    Base.metadata.create_all(bind=engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS idx_documents_search_vector
                ON documents USING GIN (search_vector);
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS idx_document_embeddings_hnsw
                ON document_embeddings USING hnsw (embedding vector_cosine_ops);
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE OR REPLACE FUNCTION documents_search_vector_trigger()
                RETURNS trigger AS $$
                BEGIN
                    NEW.search_vector := to_tsvector(
                        'english',
                        coalesce(NEW.original_filename, '') || ' ' || coalesce(NEW.raw_text, '')
                    );
                    RETURN NEW;
                END;
                $$ LANGUAGE plpgsql;
                """
            )
        )
        conn.execute(
            text(
                """
                DROP TRIGGER IF EXISTS trg_documents_search_vector ON documents;
                CREATE TRIGGER trg_documents_search_vector
                BEFORE INSERT OR UPDATE OF original_filename, raw_text ON documents
                FOR EACH ROW EXECUTE FUNCTION documents_search_vector_trigger();
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE OR REPLACE FUNCTION set_updated_at()
                RETURNS trigger AS $$
                BEGIN
                    NEW.updated_at = NOW();
                    RETURN NEW;
                END;
                $$ LANGUAGE plpgsql;
                """
            )
        )
        conn.execute(
            text(
                """
                DROP TRIGGER IF EXISTS trg_documents_updated_at ON documents;
                CREATE TRIGGER trg_documents_updated_at
                BEFORE UPDATE ON documents
                FOR EACH ROW EXECUTE FUNCTION set_updated_at();
                """
            )
        )
        conn.execute(
            text(
                """
                DROP TRIGGER IF EXISTS trg_extracted_invoices_updated_at ON extracted_invoices;
                CREATE TRIGGER trg_extracted_invoices_updated_at
                BEFORE UPDATE ON extracted_invoices
                FOR EACH ROW EXECUTE FUNCTION set_updated_at();
                """
            )
        )


if __name__ == "__main__":
    init_db()
    print("Database initialized successfully (pgvector, tables, indexes, and triggers).")
