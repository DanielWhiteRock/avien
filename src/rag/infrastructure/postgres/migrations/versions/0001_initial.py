"""Sources, chunks, ingest checklist and search traces."""

from alembic import op

revision = "0001"
down_revision = None

SCHEMA = """
create extension if not exists vector;

create table index_meta (
    id boolean primary key default true check (id),
    embedding_model text not null,
    embedding_revision text not null,
    embedding_dimension int not null,
    created_at timestamptz not null default now()
);

create table ingest_runs (
    id uuid primary key,
    origin text not null check (origin in ('setup', 'mcp', 'cli')),
    target text not null,
    status text not null check (status in ('running', 'succeeded', 'partial', 'failed')),
    files_scanned int not null default 0,
    chunks_written int not null default 0,
    embeddings_reused int not null default 0,
    embeddings_computed int not null default 0,
    error text,
    started_at timestamptz not null default now(),
    ended_at timestamptz
);

create table sources (
    id uuid primary key,
    uri text collate "C" not null unique,
    kind text not null check (kind in ('file', 'url', 'text')),
    collection text not null,
    title text not null,
    public_url text,
    media_type text not null check (media_type in ('rst', 'markdown', 'html', 'text', 'pdf')),
    content text not null,
    content_sha256 text not null,
    chunker_version int not null,
    chunk_count int not null,
    uncovered_chars int not null default 0,
    last_ingest_run_id uuid references ingest_runs (id) on delete set null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index on sources (collection, uri);

create table ingest_files (
    id uuid primary key,
    ingest_run_id uuid not null references ingest_runs (id) on delete cascade,
    uri text collate "C" not null,
    status text not null check (
        status in ('pending', 'indexed', 'unchanged', 'merged', 'empty', 'failed')
    ),
    source_id uuid references sources (id) on delete set null,
    merged_into text[] not null default '{}',
    reason text,
    finished_at timestamptz,
    unique (ingest_run_id, uri)
);
create index on ingest_files (ingest_run_id, uri) where status = 'pending';

create table chunks (
    id uuid primary key,
    source_id uuid not null references sources (id) on delete cascade,
    ordinal int not null,
    origin_path text not null,
    heading_path text[] not null,
    char_start int not null,
    char_end int not null,
    content text not null,
    token_count int not null,
    embed_sha256 text not null,
    embedding vector(768) not null,
    identifiers text[] not null,
    -- What keyword search indexes: cleaned text plus every identifier split into words.
    keyword_text text not null,
    heading_text text not null default '',
    search_vector tsvector generated always as (
        setweight(to_tsvector('english', heading_text), 'A')
        || setweight(to_tsvector('english', keyword_text), 'B')
    ) stored,
    unique (source_id, ordinal),
    check (char_end > char_start)
);
create index on chunks using gin (search_vector);
create index on chunks using gin (identifiers);
create index on chunks (embed_sha256);

create table searches (
    id uuid primary key,
    origin text not null check (origin in ('mcp', 'cli', 'eval')),
    query text not null,
    top_k int not null,
    collection text,
    config jsonb not null,
    timings_ms jsonb not null,
    weak_match boolean not null default false,
    error text,
    created_at timestamptz not null default now()
);
create index on searches (created_at desc);

create table search_results (
    id uuid primary key,
    search_id uuid not null references searches (id) on delete cascade,
    rank int not null,
    chunk_id uuid references chunks (id) on delete set null,
    source_uri text not null,
    heading_path text[] not null,
    char_start int not null,
    char_end int not null,
    score real not null,
    similarity real not null,
    ranks jsonb not null,
    unique (search_id, rank)
);
create index on search_results (chunk_id);
"""

TABLES = "search_results, searches, chunks, ingest_files, sources, ingest_runs, index_meta"


def upgrade() -> None:
    op.execute(SCHEMA)


def downgrade() -> None:
    op.execute(f"drop table {TABLES}")
