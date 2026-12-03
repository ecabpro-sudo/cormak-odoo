Cormak AI Product Images — Experimental
========================================

This experimental test release has not been verified end to end with an
authenticated generation and real billing. Do not rely on it for production
workflows. Image generation has no API-enforced price cap.

Create product imagery with Cormak from an Odoo product. An administrator
enters a prompt, checks the estimated credit cost and confirms a generation.
The request is processed in the background. Once ready, download the image and
upload it to the generation record to apply it to the product after confirmation.

Requirements
------------

* A Cormak account on a plan eligible for API access and AI processing consent.
* AI credits in Cormak. This module does not provide its own credit balance.
* The server administrator must configure an API key for each company in the
  ``CORMAK_API_KEY_COMPANY_<company_id>`` environment variable and restart Odoo.
  API keys are created at https://app.cormak.app/api and revoked there.
* Only Odoo administrators can use this initial version.

Open a product, choose **Cormak AI Image**, enter a non-confidential prompt,
check its price, then confirm. The prompt is sent to Cormak when checking the
price. The displayed amount is an estimate, not a guaranteed price cap. After
completion, open and download the image, upload it to the generation form and
choose **Apply uploaded image to product**. The previous image is replaced only
after confirmation. Keep a backup if needed.

Uninstalling the module does not revoke Cormak keys. Revoke the key in the
Cormak account and remove it from the Odoo server's environment. Store keys
outside source control and restrict access to the Odoo host and backups.

See https://cormak.app/api/docs for API and pricing details. Cormak supplies the
AI services; the Odoo module itself is free. Cormak's paid plan and credits are
separate. No automatic external publishing is performed by this module.
