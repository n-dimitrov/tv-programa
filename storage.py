"""
Cloud/Local storage abstraction layer.
Handles file operations for both local filesystem and Google Cloud Storage.
"""

import json
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Optional


class StorageProvider(ABC):
    """Abstract base class for storage providers"""

    @abstractmethod
    def read_json(self, file_path: str) -> Optional[Dict]:
        """Read JSON file and return parsed content"""
        pass

    @abstractmethod
    def write_json(self, file_path: str, data: Dict) -> bool:
        """Write data to JSON file"""
        pass

    @abstractmethod
    def file_exists(self, file_path: str) -> bool:
        """Check if file exists"""
        pass

    @abstractmethod
    def delete_file(self, file_path: str) -> bool:
        """Delete a file"""
        pass

    @abstractmethod
    def list_files(self, directory: str) -> list:
        """List files in directory"""
        pass

    @abstractmethod
    def read_text(self, file_path: str) -> Optional[str]:
        """Read text file and return content"""
        pass

    @abstractmethod
    def write_text(self, file_path: str, content: str) -> bool:
        """Write text content to file"""
        pass

    @abstractmethod
    def write_bytes(self, file_path: str, data: bytes, content_type: str = "application/octet-stream") -> bool:
        """Write binary content to file (e.g. a zip archive)"""
        pass


class LocalStorageProvider(StorageProvider):
    """Local filesystem storage provider"""

    def read_json(self, file_path: str) -> Optional[Dict]:
        """Read JSON file from local filesystem"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Error reading {file_path}: {e}")
            return None

    def write_json(self, file_path: str, data: Dict) -> bool:
        """Write JSON file to local filesystem"""
        try:
            # Ensure directory exists
            Path(file_path).parent.mkdir(parents=True, exist_ok=True)
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"Error writing {file_path}: {e}")
            return False

    def file_exists(self, file_path: str) -> bool:
        """Check if file exists locally"""
        return Path(file_path).exists()

    def delete_file(self, file_path: str) -> bool:
        """Delete local file"""
        try:
            Path(file_path).unlink()
            return True
        except Exception as e:
            print(f"Error deleting {file_path}: {e}")
            return False

    def list_files(self, directory: str) -> list:
        """List files in local directory"""
        try:
            path = Path(directory)
            if not path.exists():
                return []
            return [f.name for f in path.glob("*.json")]
        except Exception as e:
            print(f"Error listing {directory}: {e}")
            return []

    def read_text(self, file_path: str) -> Optional[str]:
        """Read text file from local filesystem"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            print(f"Error reading text {file_path}: {e}")
            return None

    def write_text(self, file_path: str, content: str) -> bool:
        """Write text file to local filesystem"""
        try:
            Path(file_path).parent.mkdir(parents=True, exist_ok=True)
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
            return True
        except Exception as e:
            print(f"Error writing text {file_path}: {e}")
            return False


    def write_bytes(self, file_path: str, data: bytes, content_type: str = "application/octet-stream") -> bool:
        """Write binary file to local filesystem"""
        try:
            Path(file_path).parent.mkdir(parents=True, exist_ok=True)
            with open(file_path, "wb") as f:
                f.write(data)
            return True
        except Exception as e:
            print(f"Error writing {file_path}: {e}")
            return False


class CloudStorageProvider(StorageProvider):
    """Google Cloud Storage provider"""

    def __init__(self, bucket_name: str):
        """Initialize GCS client"""
        self.bucket_name = bucket_name
        try:
            from google.cloud import storage

            self.client = storage.Client()
            self.bucket = self.client.bucket(bucket_name)
        except ImportError:
            raise ImportError(
                "google-cloud-storage not installed. "
                "Install it with: pip install google-cloud-storage"
            )
        except Exception as e:
            raise Exception(f"Failed to initialize Cloud Storage: {e}")

    def read_json(self, file_path: str) -> Optional[Dict]:
        """Read JSON file from Cloud Storage"""
        try:
            blob = self.bucket.blob(file_path)
            if not blob.exists():
                return None
            content = blob.download_as_string()
            return json.loads(content)
        except Exception as e:
            print(f"Error reading {file_path} from GCS: {e}")
            return None

    def write_json(self, file_path: str, data: Dict) -> bool:
        """Write JSON file to Cloud Storage"""
        try:
            blob = self.bucket.blob(file_path)
            content = json.dumps(data, ensure_ascii=False, indent=2)
            blob.upload_from_string(content.encode("utf-8"), content_type="application/json; charset=utf-8")
            return True
        except Exception as e:
            print(f"Error writing {file_path} to GCS: {e}")
            return False

    def file_exists(self, file_path: str) -> bool:
        """Check if file exists in Cloud Storage"""
        try:
            blob = self.bucket.blob(file_path)
            return blob.exists()
        except Exception as e:
            print(f"Error checking existence of {file_path}: {e}")
            return False

    def delete_file(self, file_path: str) -> bool:
        """Delete file from Cloud Storage"""
        try:
            blob = self.bucket.blob(file_path)
            blob.delete()
            return True
        except Exception as e:
            print(f"Error deleting {file_path} from GCS: {e}")
            return False

    def list_files(self, directory: str) -> list:
        """List files in Cloud Storage directory"""
        try:
            prefix = directory if directory.endswith("/") else directory + "/"
            blobs = self.client.list_blobs(
                self.bucket_name, prefix=prefix, delimiter="/"
            )
            return [blob.name.split("/")[-1] for blob in blobs if blob.name.endswith(".json")]
        except Exception as e:
            print(f"Error listing {directory} in GCS: {e}")
            return []

    def read_text(self, file_path: str) -> Optional[str]:
        """Read text file from Cloud Storage"""
        try:
            blob = self.bucket.blob(file_path)
            if not blob.exists():
                return None
            return blob.download_as_string().decode('utf-8')
        except Exception as e:
            print(f"Error reading text {file_path} from GCS: {e}")
            return None

    def write_text(self, file_path: str, content: str) -> bool:
        """Write text file to Cloud Storage"""
        try:
            blob = self.bucket.blob(file_path)
            blob.upload_from_string(content.encode("utf-8"), content_type="text/plain; charset=utf-8")
            return True
        except Exception as e:
            print(f"Error writing text {file_path} to GCS: {e}")
            return False


    def write_bytes(self, file_path: str, data: bytes, content_type: str = "application/octet-stream") -> bool:
        """Write binary file to Cloud Storage"""
        try:
            blob = self.bucket.blob(file_path)
            blob.upload_from_string(data, content_type=content_type)
            return True
        except Exception as e:
            print(f"Error writing {file_path} to GCS: {e}")
            return False


class R2StorageProvider(StorageProvider):
    """Cloudflare R2 storage provider (S3-compatible API)"""

    CONTENT_TYPES = {
        ".json": "application/json; charset=utf-8",
        ".txt": "text/plain; charset=utf-8",
    }

    def __init__(self, account_id: str, access_key_id: str, secret_access_key: str, bucket_name: str):
        """Initialize the S3 client against the account's R2 endpoint"""
        self.bucket_name = bucket_name
        try:
            import boto3
            from botocore.config import Config
            from botocore.exceptions import ClientError

            self._client_error = ClientError
            self.client = boto3.client(
                "s3",
                endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
                aws_access_key_id=access_key_id,
                aws_secret_access_key=secret_access_key,
                region_name="auto",
                config=Config(
                    retries={"max_attempts": 3, "mode": "standard"},
                    request_checksum_calculation="when_required",
                    response_checksum_validation="when_required",
                ),
            )
        except ImportError:
            raise ImportError("boto3 not installed. Install it with: pip install boto3")
        except Exception as e:
            raise Exception(f"Failed to initialize R2 storage: {e}")

    def _is_missing(self, error: Exception) -> bool:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        return code in ("NoSuchKey", "404", "NotFound")

    def read_text(self, file_path: str) -> Optional[str]:
        """Read text file from R2"""
        try:
            obj = self.client.get_object(Bucket=self.bucket_name, Key=file_path)
            return obj["Body"].read().decode("utf-8")
        except Exception as e:
            if not self._is_missing(e):
                print(f"Error reading text {file_path} from R2: {e}")
            return None

    def write_text(self, file_path: str, content: str) -> bool:
        """Write text file to R2 (content type follows the file extension)"""
        suffix = Path(file_path).suffix.lower()
        content_type = self.CONTENT_TYPES.get(suffix, "text/plain; charset=utf-8")
        return self.write_bytes(file_path, content.encode("utf-8"), content_type)

    def write_bytes(self, file_path: str, data: bytes, content_type: str = "application/octet-stream") -> bool:
        """Write binary file to R2"""
        try:
            self.client.put_object(Bucket=self.bucket_name, Key=file_path, Body=data, ContentType=content_type)
            return True
        except Exception as e:
            print(f"Error writing {file_path} to R2: {e}")
            return False

    def read_json(self, file_path: str) -> Optional[Dict]:
        """Read JSON file from R2"""
        content = self.read_text(file_path)
        if content is None:
            return None
        try:
            return json.loads(content)
        except Exception as e:
            print(f"Error reading {file_path} from R2: {e}")
            return None

    def write_json(self, file_path: str, data: Dict) -> bool:
        """Write JSON file to R2"""
        return self.write_text(file_path, json.dumps(data, ensure_ascii=False, indent=2))

    def file_exists(self, file_path: str) -> bool:
        """Check if file exists in R2"""
        try:
            self.client.head_object(Bucket=self.bucket_name, Key=file_path)
            return True
        except Exception as e:
            if not self._is_missing(e):
                print(f"Error checking existence of {file_path}: {e}")
            return False

    def delete_file(self, file_path: str) -> bool:
        """Delete file from R2"""
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=file_path)
            return True
        except Exception as e:
            print(f"Error deleting {file_path} from R2: {e}")
            return False

    def list_files(self, directory: str) -> list:
        """List JSON files directly inside an R2 directory"""
        try:
            prefix = directory if directory.endswith("/") else directory + "/"
            names = []
            paginator = self.client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self.bucket_name, Prefix=prefix, Delimiter="/"):
                for item in page.get("Contents", []):
                    if item["Key"].endswith(".json"):
                        names.append(item["Key"].split("/")[-1])
            return names
        except Exception as e:
            print(f"Error listing {directory} in R2: {e}")
            return []


R2_ENV_VARS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME")


def r2_configured() -> bool:
    """True when all R2 credentials are present in the environment"""
    return all(os.getenv(name) for name in R2_ENV_VARS)


def get_r2_provider() -> R2StorageProvider:
    """Build the R2 provider from R2_* environment variables"""
    missing = [name for name in R2_ENV_VARS if not os.getenv(name)]
    if missing:
        raise ValueError(f"R2 environment variables not set: {', '.join(missing)}")
    return R2StorageProvider(*(os.environ[name] for name in R2_ENV_VARS))


def get_storage_provider() -> StorageProvider:
    """Factory function to get appropriate storage provider based on environment"""
    environment = os.getenv("ENVIRONMENT", "local").lower()

    if environment == "cloud":
        bucket_name = os.getenv("GCS_BUCKET_NAME")
        if not bucket_name:
            raise ValueError(
                "GCS_BUCKET_NAME environment variable not set for cloud environment"
            )
        return CloudStorageProvider(bucket_name)
    elif environment == "r2":
        return get_r2_provider()
    else:
        return LocalStorageProvider()
