#!/usr/bin/env bash
# Creates multiple PostgreSQL databases in one container.
# Used by docker-compose to create both the 'airflow' and 'malaysia_stock' databases.
#
# Based on: https://github.com/mrts/docker-postgresql-multiple-databases

set -e
set -u

function create_user_and_database() {
    local database=$1
    echo "Creating database '$database'"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<-EOSQL
        CREATE DATABASE $database;
        GRANT ALL PRIVILEGES ON DATABASE $database TO $POSTGRES_USER;
EOSQL
}

function create_pipeline_user() {
    echo "Creating malaysia_stock DB user"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<-EOSQL
        DO \$\$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'malaysia_stock') THEN
                CREATE USER malaysia_stock WITH PASSWORD 'malaysia_stock';
            END IF;
        END
        \$\$;
        GRANT ALL PRIVILEGES ON DATABASE malaysia_stock TO malaysia_stock;
EOSQL
}

if [ -n "${POSTGRES_MULTIPLE_DATABASES:-}" ]; then
    echo "Multiple database creation requested: $POSTGRES_MULTIPLE_DATABASES"
    for db in $(echo $POSTGRES_MULTIPLE_DATABASES | tr ',' ' '); do
        # Skip the primary DB (already created by POSTGRES_DB)
        if [ "$db" != "$POSTGRES_DB" ]; then
            create_user_and_database "$db"
        fi
    done
    create_pipeline_user
    echo "Multiple databases created"
fi
