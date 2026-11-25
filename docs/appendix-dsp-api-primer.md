# Appendix: The DSP API primer

**Estimated time: 10 minutes. Optional background reading.**

The engine's **Activation** stage launches a campaign through a demand-side platform (DSP)
API. In this sample the DSP is simulated in-process (`marketing_engine/activation.py`), but
the simulation goes through the same steps a real DSP integration makes, and the same
tool-call pattern applies to any DSP or ad platform with an API. This page explains what
typically sits behind those calls: which account can call the API, how the login
authenticates you, and the shape of a DSP campaign API.

> [!NOTE]
> **A note on names.** DSPs name these objects differently: an ad group is a line item or an
> ad set on some platforms, an advertiser account can be called a seat or a member, and the
> link between a creative and its ad group can be called a placement or an assignment. The
> shape below is the common one, and it is the one the engine's simulated DSP follows.

## 1. Account types - which one calls the API?

Ad platforms come with a few account types; the API cares about the difference:

| Account type | Used for |
|---|---|
| **Seller** / **brand** account | Sponsored or retail ads for your own catalog, often through a separate API |
| **Advertiser account** (a seat or member on some DSPs) | Programmatic campaigns through the DSP API |
| **Agency account** | Running campaigns for several advertiser accounts on their behalf |

**Key point:** a DSP API works against an **advertiser account**, addressed by its
advertiser id (a header or a path segment on every call, below). One login can reach
several advertiser accounts, so the id tells the API which one a call acts on.

## 2. The building blocks of API access

Three separate things combine to let code call the API:

| Thing | Where | What it is |
|---|---|---|
| **Developer account** | The ad platform's developer portal | Your identity as a *developer*; where you register API applications. Separate from the ad account. |
| **OAuth application** | Inside the developer account | The platform's OAuth registration for your code. It holds one Client ID (public) and one Client Secret (private). |
| **Advertiser account** | The DSP's console | The destination where campaigns launch. |

They start unrelated. They get connected only when **you log in and consent** - that
authorization is what ties "this application" to "this ad account".

## 3. How the login works (OAuth 2.0)

Most DSP APIs use the standard OAuth 2.0 authorization-code flow. In plain terms: *you don't
give the app your password - you give it a limited, revocable token.*

```text
1. App sends you to the platform's OAuth login with its Client ID + the scope it needs (for example campaign management)
2. You log in with your ad platform account and click Allow, granting the application permission to act on your advertiser account on your behalf → the platform returns a one-time AUTHORIZATION CODE.
3. App exchanges code + Client ID/Secret  -> the platform returns a REFRESH TOKEN (+ access token)
4. From then on: app trades the refresh token for a short-lived ACCESS TOKEN (often ~1 hr), silently
```

## 4. The DSP campaign API structure

A live DSP ad is built from several objects, created in order:

```text
Campaign        -> budget, schedule (flights), optimization goal (e.g. REACH)
  └ Ad Group    -> audience/product-category targeting, bid, pacing
      └ Creative -> the image/banner, size, click-through URL
          └ Ad Experience  -> a label declaring the creative type (e.g. standard display)
              └ Association  -> links the creative to the ad group; the ad is now assembled
```

A typical call sequence (paths vary by DSP):

| # | Call | Creates |
|---|---|---|
| 1 | `POST /campaigns` | Campaign (budget, flight, goal) |
| 2 | `POST /adGroups` | Ad group (targeting, bid) |
| 3 | Asset upload + register | Image asset → `assetId` |
| 4 | `POST /creatives` | Creative (image + click URL + size) |
| 5 | Set the creative type | The ad experience, required before linking on some DSPs |
| 6 | `POST /creatives/associations` | Link creative → ad group |

Every call carries the same kind of headers: `Authorization: Bearer <access token>`, the
application's Client ID, and the advertiser account the call acts on. A careful integration
creates everything **INACTIVE**, so nothing serves or bills until a person turns it on.

This is the sequence the engine's simulated DSP runs: the Activation tab's
`create-campaign` and `create-ad-group` rows are calls 1 and 2, and `upload-asset`,
`create-creative`, `ad-experience` and `associate` are calls 3 to 6. On the engine's live
path the Activation agent would never see any of it: it reaches three MCP tools
(`search_product_categories`, `create_campaign`, `attach_display_creative`) through an
Amazon Bedrock AgentCore Gateway that authorizes the engine with AWS IAM (SigV4), and the
code behind those tools is the only place that holds the DSP credentials. That code is also
where the guardrails belong, enforced before any call leaves your account: a budget cap, a
maximum flight length, a KPI allowlist, image size and weight checks, and idempotent writes.
Without such tools, `marketing_engine/activation.py` simulates the same steps in-process
with deterministic ids, and the UI says so.
