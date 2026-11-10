#!/bin/bash
# Initialize Airflow for the music-db-project
# Run this script once to set up Airflow with the correct configuration

# Set project-specific Airflow home
export AIRFLOW_HOME=$(pwd)
export AIRFLOW__CORE__DAGS_FOLDER=$(pwd)/dags

echo "Setting up Airflow connections..."

# Create the MySQL connection
airflow connections delete db_music 2>/dev/null || true
airflow connections add db_music \
  --conn-type mysql \
  --conn-host 127.0.0.1 \
  --conn-login root \
  --conn-password example \
  --conn-schema music \
  --conn-port 3307 \
  --conn-extra '{"charset": "utf8mb4"}'

echo "✓ Airflow setup complete!"
echo ""
echo "To run Airflow commands for this project, use:"
echo "  cd $(pwd)"
echo "  export AIRFLOW_HOME=$(pwd)  # host only; do not put this in .env (astro loads .env into the containers)"
echo "  airflow dags test music_releases_test_etl"


