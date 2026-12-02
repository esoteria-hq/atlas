# Airtable task procedures

## Sales, marketing or product operations

Read the base schema and target view first. Define the record selection and field types before querying; use observed record IDs and preserve linked-record relationships.

## Activity logging

Search for an existing record by a stable external identity before appending a log entry. Record source/account/time with the observed outcome; failed writes are not successful activity.
