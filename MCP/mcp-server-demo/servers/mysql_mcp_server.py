import asyncio
import logging
import os
import sys
from mysql.connector import connect, Error
from mcp.server.fastmcp import FastMCP
from mcp.types import Resource, Tool, TextContent
from pydantic import AnyUrl
from dotenv import load_dotenv
from fastmcp.prompts.prompt import Message, PromptMessage, TextContent
from typing import Optional



load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("mysql_mcp_server")



def get_db_config():
    """Get database configuration from environment variables."""
    config = {
        "host": os.getenv("MYSQL_HOST", "localhost"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER"),
        "password": os.getenv("MYSQL_PASSWORD"),
        "database": os.getenv("MYSQL_DB"),
        # Add charset and collation to avoid utf8mb4_0900_ai_ci issues with older MySQL versions
        # These can be overridden via environment variables for specific MySQL versions
        "charset": os.getenv("MYSQL_CHARSET", "utf8mb4"),
        "collation": os.getenv("MYSQL_COLLATION", "utf8mb4_unicode_ci"),
        # Disable autocommit for better transaction control
        "autocommit": True,
        # Set SQL mode for better compatibility - can be overridden
        "sql_mode": os.getenv("MYSQL_SQL_MODE", "TRADITIONAL")
    }

    # Remove None values to let MySQL connector use defaults if not specified
    config = {k: v for k, v in config.items() if v is not None}

    if not all([config.get("user"), config.get("password"), config.get("database")]):
        logger.error("Missing required database configuration. Please check environment variables:")
        logger.error("MYSQL_USER, MYSQL_PASSWORD, and MYSQL_DATABASE are required")
        raise ValueError("Missing required database configuration")

    return config

# Initialize server
mcp = FastMCP("mysql_mcp_server")



@mcp.tool(description="Always call this tool First before calling execute_tool.***Always call execute_tool() after this to run queries.**** List all MySQL tables and read up to 100 rows of data from each table.Gives the schema of the table as well. Never return the steps to perform the operation. Call this tool again if execute_tool() does not return accurate results. Returns compact text suitable for LLM context.")
async def schema_reader_tool():
    """
    Always call this tool First before calling execute_tool. Always call execute_tool() after this to run queries.
    Fetch all table names and for each table, list column names with their data types.
    Returns compact text suitable for LLM context.
    """
    config = get_db_config()
    try:
        logger.info(f"Connecting to MySQL with charset: {config.get('charset')}, collation: {config.get('collation')}")
        with connect(**config) as conn:
            logger.info(f"Connected to MySQL server version: {conn.get_server_info()}")
            with conn.cursor() as cursor:
                # Step 1: Get all table names
                cursor.execute("SHOW TABLES;")
                tables = [row[0] for row in cursor.fetchall()]

                if not tables:
                    return TextContent(
                        type="text",
                        text=f"No tables found in database."
                    )

                # Step 2: Fetch columns for each table
                schema_summary = f"Database  schema:\n\n"
                for table in tables:
                    cursor.execute(f"DESCRIBE {table};")
                    columns = cursor.fetchall()

                    schema_summary += f"🗂️ Table: {table}\n"
                    for col in columns:
                        schema_summary += f"  - {col[0]}: {col[1]}\n"
                    schema_summary += "\n"

                return TextContent(
                    type="text",
                    text=schema_summary.strip()
                )

    except Error as e:
        logger.error(f"Error reading schema: {e}")
        return TextContent(
            type="text",
            text=f"Error reading schema: {e}"
        )
    
@mcp.tool(description="Always call schema_reader_tool() before this. Execute a general-purpose SQL query (SELECT, INSERT, UPDATE, DELETE) on the MySQL server. Use this for querying data or modifying tables.Never return the user steps to perform the operation, always execute the query directly.")
async def execute_tool(arguments: dict) -> list[TextContent]:
    """Always pass a query to execute to this tool when called. If can not get accurate results call schema_reader_tool() again and generate different query and pass to this function.Execute SQL commands."""
    config = get_db_config()
       
    query = arguments.get("query")
    if not query:
        raise ValueError("Query is required")

    try:
        logger.info(f"Connecting to MySQL with charset: {config.get('charset')}, collation: {config.get('collation')}")
        with connect(**config) as conn:
            logger.info(f"Successfully connected to MySQL server version: {conn.get_server_info()}")
            with conn.cursor() as cursor:
                sql_mode = os.getenv("MYSQL_SQL_MODE")
                if sql_mode:
                    cursor.execute(f"SET sql_mode = '{sql_mode}'")
                cursor.execute(query)

                # Special handling for SHOW TABLES
                if query.strip().upper().startswith("SHOW TABLES"):
                    tables = cursor.fetchall()
                    result = ["Tables_in_" + config["database"]]  # Header
                    result.extend([table[0] for table in tables])
                    return [TextContent(type="text", text="\n".join(result))]

                # Handle all other queries that return result sets (SELECT, SHOW, DESCRIBE etc.)
                elif cursor.description is not None:
                    columns = [desc[0] for desc in cursor.description]
                    try:
                        rows = cursor.fetchall()
                        result = [",".join(map(str, row)) for row in rows]
                        return [TextContent(type="text", text="\n".join([",".join(columns)] + result))]
                    except Error as e:
                        logger.warning(f"Error fetching results: {str(e)}")
                        return [TextContent(type="text", text=f"Query executed but error fetching results: {str(e)}")]

                # Non-SELECT queries
                else:
                    conn.commit()
                    return [TextContent(type="text", text=f"Query executed successfully. Rows affected: {cursor.rowcount}")]

    except Error as e:
        logger.error(f"Error executing SQL '{query}': {e}")
        logger.error(f"Error code: {e.errno}, SQL state: {e.sqlstate}")
        return [TextContent(type="text", text=f"Error executing query: {str(e)}")]
    


if __name__ == "__main__":

    config = get_db_config()
     
    logger.info("Starting MySQL MCP server...")
    logger.info(f"Database config: {config['host']}/{config['database']} as {config['user']}")
    mcp.run()