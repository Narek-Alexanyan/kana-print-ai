# KANA Print AI — Payments, Legal/Tax & Domain Research (Armenia)

All sources were accessed on **2026-10-26** unless noted otherwise.

Confidence tags:
- **VERIFIED (primary)**: read in an official or primary document.
- **VERIFIED (secondary)**: read in a third-party library, article or vendor page.
- **UNVERIFIED**: not confirmed, or taken only from search snippets or memory.

None of the legal or tax content is advice. **All of section 3 needs confirmation from a qualified Armenian tax adviser or lawyer.** No accounts were created and no one was contacted.

---

## 1. Ameriabank vPOS (online acquiring)

### 1.1 API type and operations
- **It is Ameriabank's own REST API (vPOS 3.x), not the ArCa/BPC `register.do` API.**
  - The public help page lists POST operations under `api/VPOS/`:
    - Payments: `InitPayment`, `GetPaymentId`, `GetPendingTransactions`, `ConfirmPayment`, `GetPaymentDetails` (order status), `RefundPayment`, `CancelPayment` (reversal).
    - Bindings: `GetBindings`, `ActivateBinding`, `DeactivateBinding`, `MakeBindingPayment`.
    - Other: `SSNCheck` (undocumented).
  - **VERIFIED (primary)** — https://servicestest.ameriabank.am/VPOS/help
  - Card processing behind the bank is still the ArCa processing centre. Under the hood this is a bank-branded front end.
- **Hosts:**
  - Test: `servicestest.ameriabank.am/VPOS/`
  - Production: `services.ameriabank.am/VPOS/`
  - Transaction-info SOAP service: `payments.ameriabank.am/Admin/webservice/TransactionsInformationService.svc`
  - Credentials are ClientID, Username and Password.
  - **VERIFIED (secondary)** — https://dev.to/boolfalse/ameriabank-idram-v-pos-integration-to-your-laravel-php-app-e55 (published 2023-11-15)
- **Protocol:** REST for payments; SOAP only for admin/reporting such as `GetTransactionList`. **VERIFIED (secondary)** — https://packagist.org/packages/davit-vardanyan/ameriabank-vpos-php (unofficial client for vPOS 3.1, v1.0.1, 2026-08-27)

### 1.2 Two-stage payments (pre-auth, then confirm)
- `ConfirmPayment` exists for two-stage payments.
- The default test setup supports only one-step payments plus Refund and Cancel. **The bank has to authorise two-stage separately.** **VERIFIED (secondary)** — dev.to article above.
- The bank's terms list "pre-authorization-confirmation function … at the Merchant's discretion" (clause 9.4.3). If you activate it, the merchant bears all risk. **VERIFIED (primary)** — https://ameriabank.am/Portals/0/files/Business/pos/green/Internet_Acquiring_Terms_and_Conditions_ed9_eng.pdf (ed. 9, effective 2026-04-27)
- **Fit for KANA:** a pre-auth hold while an image is processed, then capture or cancel, is technically possible. It needs the bank to enable it. A simpler alternative is one-stage payment plus `RefundPayment` (refund is on by default, per clause 9.3).

### 1.3 Callback / BackURL behaviour and verification
- After payment the bank redirects the browser to BackURL with `orderID`, `resposneCode` (misspelled on the wire), `paymentID`, `opaque` and `description`.
- **These parameters are unsigned. Never trust them.** Server-side, call `GetPaymentDetails` and check all of the following:
  - OrderID matches your record.
  - The approved amount (not the deposited amount, which drops after refunds) equals the expected amount.
  - The status is a known "paid" status. Treat any unknown status as unpaid.
- Do not retry Confirm, Refund, Cancel or MakeBindingPayment after a transport timeout. Reconcile with `GetPaymentDetails` instead.
- `paymentID` is upper-case at InitPayment and lower-case in the callback, so compare case-insensitively.
- Non-ASCII (Armenian) descriptions came back garbled.
- **VERIFIED (secondary)** — packagist davit-vardanyan/ameriabank-vpos-php README.
- No evidence of a separate server-to-server webhook was found. The design should assume **browser redirect plus a polling/verify job** (for example via `GetPendingTransactions` or `GetPaymentDetails`). **UNVERIFIED**: confirm with vpos.support@ameriabank.am.

### 1.4 Binding / card-on-file
- `GetBindings`, `ActivateBinding`, `DeactivateBinding` and `MakeBindingPayment` are listed. **VERIFIED (primary)** — help page.
- Clause 9.4.2: card-number linking, "including for the cases when no 3D secure authentication is required", is at the merchant's risk. **VERIFIED (primary)** — ed. 9 terms.
- The unofficial client never saw binding calls succeed on the sandbox. **VERIFIED (secondary)**.

### 1.5 Currencies
- Clause 3.5: the merchant may accept AMD and foreign currencies offered by the bank. Transactions in the territory of Armenia must be in AMD only. **VERIFIED (primary)** — ed. 9 terms.
- AMD is ISO code "051". USD, EUR and RUB codes appear in the vendor PDF, but only AMD was observed working. **VERIFIED (secondary)** — packagist.

### 1.6 Test environment
- Test OrderIDs fall in the range 2350301–2350400, with 10 AMD amounts.
- Certification needs at least 5 successful REST payments with completed status.
- Test credentials come by email after you create an Ameria Business account.
- **VERIFIED (secondary)** — dev.to article and the search snippet of the WP plugin page https://wordpress.org/plugins/payment-gateway-for-ameriabank/

### 1.7 Fees — published tariffs, VERIFIED (primary), ed. 9 effective 2026-04-27

| Card type | Fee |
|---|---|
| ArCa cards | **1.5%** |
| Visa/Mastercard of ArCa member banks | **2.7%** |
| Visa/Mastercard of non-ArCa banks | **2.7%** |

- Fees include VAT where applicable.
- Individual rates can be negotiated (clause 1.2).
- **Settlement:** within 5 banking days after confirmation by the Processing Center (clause 3.1).
- **Reserve:** the bank may require a guarantee deposit and set transaction limits (Annex 1).
  - Above AMD 330M average monthly turnover in any industry, the reserve is 10% of average monthly turnover.
  - Online/phone consulting services are capped at AMD 50,000 per transaction. KANA (~500–2000 AMD per image) is far below that, but check that the bank does not classify KANA as "consulting".
- Source: https://ameriabank.am/Portals/0/files/Business/pos/green/Internet_Acquiring_Terms_and_Conditions_ed9_eng.pdf

### 1.8 Onboarding and website requirements — VERIFIED (primary), ed. 9 terms §4 plus requirements list
- **Merchant entity:** the company must be an **RA resident**. The website's mandatory language is **Armenian**. Source: "List of Minimum Requirements to the Company and its Website", ed. 3, effective 22.04.2022 — https://ameriabank.am/userfiles/file/Internet_Acquiring_requirements_arm.pdf (Armenian, translated by me).
- **Application:** via an Application-Agreement, which can be signed through the bank's remote banking. Service activation takes about 5 banking days.
- **Website must show:**
  - "About us"
  - Contacts: physical address, phone, email
  - Full description of the services
  - Legal limitations
  - **Prices in AMD (mandatory)**
  - Delivery terms, including limits on delivery outside Armenia
  - **Return/refund terms**
  - **Privacy policy (plus cookie policy if applicable)**
  - Website security and card-data-use rules
  - Eligibility for special offers
  - **Colour logos of accepted card schemes**
  - Free-trial terms if offered: start date of charging, auto-charge notice, how to cancel, refund procedure. Clause 3.8 also requires notice at least 7 days before a trial expires.
- **Other technical and operational conditions:**
  - Proof of domain control (4.7).
  - TLS/encryption certificate (4.8).
  - All links must be real (4.11).
  - The service may be used only for the website named in the agreement.
  - No surcharging card payments (3.10).
  - No cash refunds for card payments. Refunds go back to the card (3.11).
  - Keep transaction records for 3 years (from the ed. 4 terms; ed. 9 has similar wording).
  - Give the bank 7 business days' notice of a change of business area or URL (3.16).
- **Apple Pay** is available as an option (2.3).
- **3-D Secure two-factor authentication is on by default** (9.3).
- **Contacts:** +374 10 561111, office@ameriabank.am. vPOS support: vpos.support@ameriabank.am (from the WP plugin listing; VERIFIED secondary via search snippet).

---

## 2. Alternatives in Armenia

### 2.1 ArCa (Armenian Card) gateway — the BPC/RBS-style API used by many banks
- **Endpoints:**
  - Production: `https://ipay.arca.am/payment/rest/`
  - Test: `https://ipaytest.arca.am:8445/payment/rest/`
- **Operations:**
  - `register.do`, `registerPreAuth.do` (two-stage)
  - `deposit.do` (capture), `reverse.do`, `refund.do`
  - `getOrderStatus.do`, `getOrderStatusExtended.do`
  - Binding operations (`bindCard`/`makeBindingPayment`-style), `verifyEnrollment`
- Requests are form-urlencoded with userName and password. `returnUrl` is required, and `clientId`/`jsonParams` are supported for bindings.
- **VERIFIED (secondary)**: source code of https://github.com/tobelyan/omnipay-arca (src/Message/AbstractRequest.php and its \*Request.php files). The README says it works for "ACBA, ASHIB, INECO and other arca.am partner banks".
- The .NET client Solart.Arca.Client describes ArCa as "BPC Ipay" with two-stage pre-auth and capture. **VERIFIED (secondary, search snippet only)** — https://www.nuget.org/packages/Solart.Arca.Client
- **Official ArCa documentation is not public.** Banks provide it after contract. **UNVERIFIED** (not found).
- **ArCa member banks named by a vendor:** Ameriabank, Inecobank, Evocabank, Converse, AraratBank, ACBA, AmioBank, IDBank, Ardshinbank. Inecobank whitelists API source IPs. **VERIFIED (secondary, vendor)** — https://paynet.am/en/blog/choosing-payment-provider-armenia (2026-06-24)
- **Indicative fees from search snippets of bank pages (VERIFIED secondary / snippet; Inecobank page returned 403 on direct fetch):**

| Bank | ArCa cards | Visa/Mastercard (ArCa/AM banks) | Foreign cards | Source |
|---|---|---|---|---|
| Inecobank vPOS | 1.7% | 2.4% | 3% | https://www.inecobank.am/en/Business/business-tools/payment-solutions/vpos (cites CBA Decision 27-N of 09.02.2026 caps) |
| AraratBank | 1% | 1.5% (AM-issued) | — | https://www.araratbank.am/en/more./278/ |

  Rates are negotiable.

### 2.2 Idram (e-wallet) merchant API
- **Flow:**
  1. The merchant POSTs an HTML form to `https://web.idram.am/payment.aspx` (some examples use `money.idram.am`). Fields: `EDP_LANGUAGE`, `EDP_REC_ACCOUNT` (merchant IdramID), `EDP_DESCRIPTION`, `EDP_AMOUNT`, `EDP_BILL_NO`, and optionally `EDP_EMAIL`. Any non-EDP_ fields are echoed back.
  2. Idram makes two server-to-server POSTs to the merchant's **RESULT_URL**:
     - **Precheck:** `EDP_PRECHECK=YES` with `EDP_BILL_NO`, `EDP_REC_ACCOUNT` and `EDP_AMOUNT`. The merchant must reply with plain `OK`, or the payment is blocked and the user is sent to FAIL_URL.
     - **Confirmation:** `EDP_BILL_NO`, `EDP_REC_ACCOUNT`, `EDP_PAYER_ACCOUNT`, `EDP_AMOUNT`, `EDP_TRANS_ID`, `EDP_TRANS_DATE` and `EDP_CHECKSUM`.
  3. The browser goes to SUCCESS_URL or FAIL_URL.
- **Checksum:** `MD5(EDP_REC_ACCOUNT:EDP_AMOUNT:SECRET_KEY:EDP_BILL_NO:EDP_PAYER_ACCOUNT:EDP_TRANS_ID:EDP_TRANS_DATE)`, compared case-insensitively. MD5 is weak, so also check the amount and account against your own records.
- Idram staff set up the 3 URLs, the secret key and the email after a contract is signed.
- **VERIFIED (secondary)** — https://www.slideshare.net/slideshow/idram-merchant-api-idram-payment-system-merchant-interface-description/228443396 (undated, upload looks like ~2020-02) and the dev.to article above.
- There is no public test environment and no pollable status API, so the callback is the only confirmation. **VERIFIED (secondary, vendor)** — paynet.am blog.
- Idram fees: **UNVERIFIED**.

### 2.3 Telcell Wallet
- Merchants get a Shop ID and Shop Key, AMD only. A contract with Tel-Cell CJSC is required before you receive the configuration.
- No public test environment or status API (per Paynet).
- **VERIFIED (secondary)** — paynet.am blog; WooCommerce plugin listing https://discover.commoninja.com/wordpress/plugin/payment-gateway-for-telcell (snippet).
- The API spec is not public. Fees: **UNVERIFIED**.

### 2.4 Aggregator option
- Paynet (paynet.am) is a single API over bank vPOS, Idram and Telcell plus e-HDM receipts.
- Vendor-stated pricing: 20 AMD per live payment, 3 AMD per standalone receipt, free under 500 AMD.
- The merchant keeps its own bank and wallet contracts, and Paynet does not hold funds.
- Webhooks are HMAC-SHA256 signed.
- **VERIFIED (secondary, vendor claim)** — https://paynet.am/en/blog/choosing-payment-provider-armenia

### 2.5 Stripe
- **Armenia is not on Stripe's supported-country list.** **VERIFIED (primary)** — https://stripe.com/global
- Workarounds such as Stripe Atlas (a US LLC) are possible. That is **UNVERIFIED** here and has tax and legal implications.

### 2.6 Paddle
- Armenia (AM) appears in Paddle's supported-countries table as a **buyer** country (USD, tax inclusive). **VERIFIED (secondary, search snippet)** — https://developer.paddle.com/concepts/sell/supported-countries-locales
- Seller eligibility and payout rails for an Armenian entity: **UNVERIFIED**. The partner page is behind login.

### 2.7 Lemon Squeezy
- Armenia is listed under "Bank payouts supported in the following countries". AMD is a supported currency. Bank payouts are made in USD. **VERIFIED (secondary/official docs)** — https://docs.lemonsqueezy.com/help/getting-started/supported-countries
- Hold periods and fees vary. Lemon Squeezy is owned by Stripe (since 2024 — **UNVERIFIED**, from memory).

### 2.8 PayPal
- Reports say Armenian accounts can **send but not receive** (Armenian Weekly, 2024-04-29: https://armenianweekly.com/2024/04/29/does-paypal-work-in-armenia/).
- No evidence of a change through 2026 was found. **UNVERIFIED** for the current state.

---

## 3. Legal / tax essentials — ALL NEED QUALIFIED ADVISOR CONFIRMATION

### 3.1 Turnover tax vs VAT
- **Turnover tax ceiling:** AMD 115M prior-year turnover, unchanged for 2026.
- **VAT:** registration is mandatory above AMD 115M (Tax Code Art. 59(2)), at 20% VAT.
- **Turnover tax rate:** "other activities" is 10% headline, with a 6% documented-expense deduction and a 4.5% floor.
- **Election:** by 20 February, or within 20 days of a new entity's registration.
- **Micro-business:** the AMD 24M ceiling excludes software, information processing and design, so KANA is likely excluded.
- **IT 1% regime:** for certified companies on a government list of high-tech activities, under HO-500-N, until 31.12.2031. Whether KANA's activity code qualifies is **unknown**.
- **VERIFIED (secondary, accounting firm)** — https://alphaaccounting.am/blog/armenia-tax-changes/ (2026-10-01)
- A beancount.io article (2026-10-03) mentions turnover tax being "doubled" for trade/manufacturing in 2026: **UNVERIFIED**, check.

### 3.2 Cash register / e-HDM for online card payments — ambiguous
- **Tax Code Art. 380(1):** an HDM is mandatory for cash or **payment-card** settlements in retail sales through shopping facilities, works for the public, or "**providing services to the public**", except in the Art. 380(3) list. That list does **not** expressly exempt e-commerce.
- **Tax Code Art. 380.1(1):** an **electronic** cash register (e-HDM) "**may** be used" for orders received through a website or app.
- **Tax Code Art. 380.1(1.1):** e-HDM is mandatory only for ride-hailing and taxi.
- **VERIFIED (primary, official translation on ARLIS)** — https://www.arlis.am/en/acts/205620. The header says it has changes up to HO-499-N of 04.12.2024, so the translation may lag.
- **Secondary commentary conflicts:**
  - vcr.am says website distance sales are exempt from hardware HDM under 380(3) and e-HDM is voluntary — https://vcr.am/en (vendor).
  - Paynet says Armenian sales require an e-HDM receipt (vendor).
  - beancount and armenian-lawyer.com say HO-309-N extends e-cash-register obligations from 01.01.2027, but sectors depend on a pending government decision.
- **Action:** have an Armenian accountant confirm whether B2C online card payments for KANA's service need fiscal receipts. Plan for integrating an e-HDM either way; vendors such as Paynet and VCR offer it.

### 3.3 Consumer protection — refunds for digital services
- New EU-aligned (CEPA) consumer-protection rules in force from **1 July 2026** give a **14-day no-reason withdrawal** for distance contracts.
- Electronic contracts need an explicit payment-obligation confirmation, and the order button must be labelled accordingly (e.g. "order with obligation to pay").
- **VERIFIED (secondary, news via search snippets; the ARKA page returned 403)**:
  - https://arka.am/en/news/economy/armenia-introduces-a-14-day-cancellation-period-for-remote-purchases-regulator-on-new-rules/
  - https://finport.am/full_news.php?id=56763&lang=3
  - https://caucasuswatch.de/en/news/armenia-advances-eu-aligned-consumer-protection-reform.html
- **Exceptions for digital content or fully performed services** (as in the EU CRD, which requires express consent plus acknowledgement of losing the withdrawal right): **UNVERIFIED** for Armenia. This is critical for prepaid credits. Get the adopted text from arlis.am. Design for it anyway:
  - an explicit "start processing now / waive withdrawal" consent checkbox;
  - unused credits refundable;
  - a clear refund policy, which Ameriabank requires anyway.

### 3.4 Personal data (Law HO-49-N, 18.05.2015, in force 01.07.2015)
- **Art. 23 — notifying the Agency:**
  - Notifying the Personal Data Protection Agency before processing is **optional** in general.
  - It is **mandatory** before processing **biometric or special-category** data, and also on the Agency's request.
  - Uploaded artwork is normally not biometric. Photos of people processed for identification could be. **Flag for counsel.**
- **Art. 27 — cross-border transfer:**
  - Allowed with the data subject's consent, or where the transfer is necessary for the processing purpose.
  - No permission is needed if the destination country has adequate protection, meaning it is covered by an international agreement or on the Agency's published list.
  - Otherwise, transfer needs Agency **permission** based on a contract with approved safeguards. The Agency decides within 30 days.
- **VERIFIED (primary, English translation)** — https://mediainitiatives.am/wp-content/uploads/2017/11/RA-Law-on-Protection-of-Personal-Data-in-English.pdf
- The Agency's list reportedly includes EU/EEA countries. **UNVERIFIED**; the 2026 law-firm notes are https://vlolawfirm.com/legal-updates/armenia-2026-q2-data-protection.
- **US cloud (e.g. AWS us-east, US AI APIs)** may need consent-based transfer, or Agency permission if the US is not on the list. **UNVERIFIED.**
- A claimed data-localisation requirement (vlolawfirm FAQ) **does not appear in the 2015 text I read**. **UNVERIFIED**, likely inaccurate, but confirm.
- 2026 amendments reported by law firms: **UNVERIFIED**.

---

## 4. Domain

- **kanaprint.ai:**
  - RDAP at the .ai registry (Identity Digital) returned **HTTP 404 "Object not found"**, so it **appears unregistered** as of 2026-10-26.
  - Control check: google.ai returns 200.
  - Lookup: https://rdap.identitydigital.services/rdap/domain/kanaprint.ai. **VERIFIED (primary, live lookup)**.
  - Availability can change at any moment, and premium or reserved status was not checked.
- **kanaprint.com:** Verisign RDAP returned 404, so it also appears unregistered — https://rdap.verisign.com/com/v1/domain/kanaprint.com
- **.ai price ballpark:** **2-year minimum** registration and renewal.

| Registrar | Price | Source |
|---|---|---|
| Cloudflare (at-cost) | ~US$80/yr (registry wholesale reportedly rose from $70 to $80 on 2026-03-05), so ~US$160 minimum spend | https://costgoat.com/compare/domains/ai (updated 2026-10-20) |
| Namecheap | ~US$90–93 first year, ~US$115/yr renewal | https://namefi.io/r/en/blog/ai-tld-registrars |
| Epik | US$74.95 | https://domainoffer.net/tld/ai?page=1 |

  - VERIFIED (secondary, search snippets).
- **Trademark: NOT checked** (Armenian IP Office, WIPO, EUIPO). The name "KANA" may conflict, so a search is recommended.
- **Ameriabank requirement:** the merchant must prove control of the domain (clause 4.7). Register the domain in the company's name.

---

## 5. Gaps / to confirm directly
1. Whether Ameriabank has server-to-server notifications.
2. Whether two-stage payments and bindings can be enabled for KANA's business type.
3. Whether the bank would classify KANA as "online consulting" (AMD 50k per-transaction cap).
4. Idram and Telcell fees and contracts.
5. Whether e-HDM is mandatory for B2C online card sales.
6. Digital-content exceptions to the 14-day withdrawal right.
7. The Agency's adequacy list (US?).
8. Turnover-tax activity classification and 2026 rate changes.
