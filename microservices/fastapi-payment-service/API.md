# NBC Open API inventory

[Open API v1.0.2](https://bakong.nbc.gov.kh/download/KHQR/integration/Bakong%20Open%20API%20Document.pdf) sections 1–8. Section 8 adds the operation missing from the overview. All bodies use JSON.

No. | API | Method | Endpoint | Authentication | Body | Successful data
---|---|---|---|---|---|---
1 | Register | POST | /v1/request_token | None | email, organization, project | null
2 | Verify email code | POST | /v1/verify | None | code (20 characters) | token
3 | Renew | POST | /v1/renew_token | None | email | token
4 | Deeplink | POST | /v1/generate_deeplink_by_qr | None | qr, optional sourceInfo (appIconUrl, appName, appDeepLinkCallback) | shortLink
5 | MD5 | POST | /v1/check_transaction_by_md5 | Bearer | md5 | transaction
6 | Full hash | POST | /v1/check_transaction_by_hash | Bearer | hash | transaction
7 | Short hash | POST | /v1/check_transaction_by_short_hash | Bearer | hash (8), amount (number), currency | transaction
8 | Account | POST | /v1/check_bakong_account | Bearer | accountId | null
9 | MD5 list | POST | /v1/check_transaction_by_md5_list | Bearer | JSON array of 1-50 md5 | rows
10 | Hash list | POST | /v1/check_transaction_by_hash_list | Bearer | JSON array of 1-50 hashes | rows
11 | Instruction reference | POST | /v1/check_transaction_by_instruction_ref | Bearer | instructionRef | transaction
12 | External reference | POST | /v1/check_transaction_by_external_ref | Bearer | externalRef | transaction

Operations 9-12 are not in the v1.0.2 PDF. Their formats follow two independent open-source clients (Ruby bakong-open-api, Python bakong-khqr). List rows have status (SUCCESS, NOT_FOUND, FAILED or STATIC_QR), md5 or hash, message and data.

HTTP 200 envelopes have responseCode (0 success, 1 failure), responseMessage, optional nullable errorCode and data. Transactions include hash, fromAccountId, toAccountId, currency, amount and optional description. NBC does not specify a separate bill field. Match the stored QR's MD5 even for hash lookups. Description is free text.

Error codes in order from 1 through 11 indicate missing transaction, unsupported static QR, failed transaction, link provider failure, missing fields, unauthorized, email outage, existing registration, connectivity failure, missing registration and unknown account. HTTP errors include 400, 401, 403, 404, 429 and 500. Use the Open API table over the older integration guide's ambiguous failure example.

[Integration guide](https://bakong.nbc.gov.kh/en/download/KHQR/integration/QR%20Payment%20Integration.pdf) describes a 90-day lifetime. The verification code is for enrollment. There is no documented access-token introspection operation. [Content guideline](https://bakong.nbc.gov.kh/en/download/KHQR/integration/KHQR%20Content%20Guideline%20v.1.3.pdf) covers tags 29 and 30. The [SDK guide](https://bakong.nbc.gov.kh/en/download/KHQR/integration/KHQR%20SDK%20Document.pdf) adds mandatory dynamic expiry in 99/01.
