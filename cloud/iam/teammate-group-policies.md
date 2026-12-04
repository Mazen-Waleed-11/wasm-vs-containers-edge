# IAM group `wvc-team` (Omar, Yahia, Saif) — attach these AWS-managed policies
- AmazonEC2ReadOnlyAccess          – see the two nodes
- AmazonSSMFullAccess              – open Session Manager shells on the nodes (no SSH keys)
- AmazonS3ReadOnlyAccess           – browse dataset/results in S3 (uploads happen from the nodes' role)
- CloudWatchReadOnlyAccess         – see Lambda logs and EC2 metrics for screenshots
- AWSLambda_ReadOnlyAccess         – see the processor function
- IAMUserChangePassword            – change password on first sign-in
Turn on MFA for every user. Never share access keys; nobody needs them.
