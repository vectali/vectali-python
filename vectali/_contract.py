# Generated from OpenAPI. DO NOT EDIT.
ROUTES = {"health":"/health","convertImage":"/api/v1/vectorize","getAllowance":"/api/v1/billing","getVector":"/api/v1/files/{conversion_id}/{format}"}
LIMITS = {"bytes":10485760,"pixels":4000000,"side":4096}
FORMATS = ["svg","pdf","eps","dxf"]
IDEMPOTENCY_PATTERN = "^[A-Za-z0-9._:-]{8,128}$"
PUBLIC_ROUTES = ["/health"]
