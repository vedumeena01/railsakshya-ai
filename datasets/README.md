# Datasets

Only synthetic data. See [DATASET_CARD.md](DATASET_CARD.md) for contents, licences and weaknesses.

```powershell
$py = "$env:USERPROFILE\.railsakshya\venv\Scripts\python.exe"     # after scripts\setup.ps1 -Dev
& $py datasets\generate_dataset.py --transcripts 6000 --seed 2027
& $py datasets\validate_dataset.py
```

> **DATA PRIVACY RULE:**
> - NEVER commit real/confidential Railway voice logger recordings (`.wav`, `.mp3`, etc. are `.gitignore`d).
> - Store only synthetic dataset generation scripts, schemas, manifests, and evaluation splits here.
> - Authorized SCoR recordings (if provided in Stage 2) must stay strictly local/air-gapped under Railway confidentiality terms.
