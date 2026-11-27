# Profile B: Google Cloud Staging (Cloud Run + Cloud SQL Postgres + Cloud KMS + Secret Manager)
# Do NOT apply without reviewing planned resources and billing estimates.

terraform {
  required_version = ">= 1.6.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

variable "project_id" { type = string }
variable "region" {
  type    = string
  default = "asia-south1"
}

provider "google" {
  project = var.project_id
  region  = var.region
}

resource "google_kms_key_ring" "bookit_ring" {
  name     = "bookit-staging-ring"
  location = var.region
}

resource "google_kms_crypto_key" "user_kek" {
  name            = "bookit-user-kek"
  key_ring        = google_kms_key_ring.bookit_ring.id
  rotation_period = "7776000s" # 90 days
}

resource "google_secret_manager_secret" "workload_jwt_secret" {
  secret_id = "bookit-workload-jwt-secret"
  replication {
    auto {}
  }
}

resource "google_service_account" "hub_sa" {
  account_id   = "bookit-hub-staging"
  display_name = "Bookit Group Orchestrator (No Vault KMS Decrypt)"
}

resource "google_service_account" "pa_sa" {
  account_id   = "bookit-pa-staging"
  display_name = "Bookit Personal Agent Runtime (Least-Privilege KMS)"
}

resource "google_kms_crypto_key_iam_member" "pa_kms_user" {
  crypto_key_id = google_kms_crypto_key.user_kek.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_service_account.pa_sa.email}"
}
