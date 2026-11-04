"""Export evidence first; explicitly empty project buckets before Terraform destroy."""
import argparse

from scripts.manage import outputs, session, terraform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-account", required=True)
    args = parser.parse_args()
    cfg = outputs()
    base = session(region=cfg["region"])
    account = base.client("sts").get_caller_identity()["Account"]
    if args.confirm_account != account or account != cfg["account_id"]:
        raise ValueError("Account confirmation does not match the deployment")
    s3 = base.client("s3")
    expected_suffix = f'-{account}-{cfg["region"]}'
    for bucket in cfg["bucket_names"].values():
        if not bucket.startswith("nusadata-dev-") or not bucket.endswith(expected_suffix):
            raise ValueError("Unexpected bucket outside project boundary: " + bucket)
        for page in s3.get_paginator("list_multipart_uploads").paginate(Bucket=bucket):
            for upload in page.get("Uploads", []):
                s3.abort_multipart_upload(Bucket=bucket, Key=upload["Key"], UploadId=upload["UploadId"])
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
            objects = [{"Key": item["Key"], "VersionId": item["VersionId"]} for field in ("Versions", "DeleteMarkers") for item in page.get(field, [])]
            for start in range(0, len(objects), 1000):
                result = s3.delete_objects(Bucket=bucket, Delete={"Objects": objects[start:start + 1000]})
                if result.get("Errors"):
                    raise RuntimeError(str(result["Errors"]))
        # Covers unversioned buckets as well.
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            objects = [{"Key": item["Key"]} for item in page.get("Contents", [])]
            if objects:
                result = s3.delete_objects(Bucket=bucket, Delete={"Objects": objects})
                if result.get("Errors"):
                    raise RuntimeError(str(result["Errors"]))
        print("Emptied project bucket:", bucket)
    terraform("destroy")


if __name__ == "__main__":
    main()
