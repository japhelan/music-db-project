#!/bin/bash
set -euo pipefail

# Run once to initialize Airflow. Override credentials through environment variables.
AIRFLOW_DB_MUSIC_HOST=${AIRFLOW_DB_MUSIC_HOST:-127.0.0.1}
AIRFLOW_DB_MUSIC_PORT=${AIRFLOW_DB_MUSIC_PORT:-3307}
AIRFLOW_DB_MUSIC_USER=${AIRFLOW_DB_MUSIC_USER:-root}
AIRFLOW_DB_MUSIC_PASSWORD=${AIRFLOW_DB_MUSIC_PASSWORD:-example}
AIRFLOW_DB_MUSIC_DATABASE=${AIRFLOW_DB_MUSIC_DATABASE:-music}

# Set project-specific Airflow home
export AIRFLOW_HOME=$(pwd)
export AIRFLOW__CORE__DAGS_FOLDER=$(pwd)/dags

echo "Setting up Airflow connections..."

# Create the MySQL connection
airflow connections delete db_music 2>/dev/null || true
airflow connections add db_music \
  --conn-type mysql \
  --conn-host "$AIRFLOW_DB_MUSIC_HOST" \
  --conn-login "$AIRFLOW_DB_MUSIC_USER" \
  --conn-password "$AIRFLOW_DB_MUSIC_PASSWORD" \
  --conn-schema "$AIRFLOW_DB_MUSIC_DATABASE" \
  --conn-port "$AIRFLOW_DB_MUSIC_PORT" \
  --conn-extra '{"charset": "utf8mb4"}'

echo "✓ Airflow setup complete!"
echo ""
echo "To run Airflow commands for this project, use:"
echo "  cd $(pwd)"
echo "  export AIRFLOW_HOME=$(pwd)  # host only; do not put this in .env (astro loads .env into the containers)"
echo "  airflow dags test music_releases_test_etl"


