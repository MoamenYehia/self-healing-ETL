import pandera.pandas as pa 
import pandas as pd 

SALES_SCHEMA = pa.DataFrameSchema(columns={
    "order_id": pa.Column(pa.Int, nullable=False , unique=True),
    "customer_id": pa.Column(pa.Int, nullable=False),
    "customer_email":pa.Column(pa.String,checks=pa.Check.str_matches(r"[^@]+@[^@]+\.[^@]+"), nullable=False),
    "amount": pa.Column(pa.Float, nullable=False, checks=pa.Check.ge(0)),
},
strict=True,
coerce=False)


def validate_sales_data(file_path: str)->tuple[bool , str]:
    try:
        df= pd.read_csv(file_path)
        SALES_SCHEMA.validate(df,lazy=True)

        return True , "Schema Validation Passed !"
    except pa.errors.SchemaErrors as err:
        error_report= err.failure_cases.to_string(index=False)
        return False , error_report
    except Exception as err:
        return False , f"Error in the CSV file (broken) or File read error: {err}"

if __name__ =="__main__":
    broken_csv=("order_id,customer_id,customer_email,price\n"
        "101,5001,alice@example.com,$120.50\n"
        "102,5002,not-an-email,-50.0\n")
    with open("test_run/broken_sales.csv", "w") as f:
        f.write(broken_csv)

    is_valid, report = validate_sales_data("test_run/broken_sales.csv")
    print("Is Valid:", is_valid)
    print("Report:\n", report)    