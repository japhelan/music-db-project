from airflow.sdk import dag, task
from datetime import datetime
import pandas as pd
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.mysql.hooks.mysql import MySqlHook


@dag(
    start_date=datetime(year=2023, month=1, day=1, hour=9, minute=0),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
)
def music_releases_test_etl():
    @task()
    def extract_data():
        # Print message, return a response
        print("Getting music releases")
        raw_df = pd.read_json("./data-acquisition/raw/releases_2018.jsonl", lines=True)
        # Nested columns (e.g. artist-credit) can't be serialized to XCom by pyarrow
        return raw_df[["id", "title"]]

    @task()
    def transform_data(raw_data):
        # Transform response to a list
        transformed_data = raw_data[["id", "title"]]
        return transformed_data

    @task()
    def load_data(transformed_data):
        mysql_hook = MySqlHook(mysql_conn_id="db_music")
        data_to_insert = transformed_data[:10]
        target_table = "test_table"
        target_columns = ["album_id", "title"]

        mysql_hook.insert_rows(
            table=target_table,
            rows=data_to_insert.values.tolist(),
            target_fields=target_columns,
            replace=True,
        )

    # Set dependencies using function calls
    raw_dataset = extract_data()
    transformed_dataset = transform_data(raw_dataset)
    load = load_data(transformed_dataset)


# Allow the DAG to be run
music_releases_test_etl()
