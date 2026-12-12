# Google integrations setup

GSC OAuth credentials and Gemini API credentials are separate. GSC uses an OAuth
client secret to authorize a user's Search Console account. Prompt generation
uses a Gemini API key and never uses the OAuth token.

## Google Search Console OAuth

1. In [Google Cloud Console](https://console.cloud.google.com/), create or select
   a project for this application.
2. Open **APIs & Services → Library**, find **Google Search Console API**, and
   enable it for the project.
3. Configure the app in **Google Auth Platform**. Add the application name and
   support contact, choose the appropriate audience, and add the read-only scope
   `https://www.googleapis.com/auth/webmasters.readonly`. If the app is in
   testing mode, add each account that will authorize it under test users.
4. Create an OAuth client with application type **Web application**. Add this
   exact authorized redirect URI for the local configuration:

   ```text
   http://localhost:8000/v1/integrations/gsc/callback
   ```

   The URI must match `GOOGLE_OAUTH_REDIRECT_URI` exactly, including scheme,
   port, path, and trailing slash behavior. For a deployed environment, use its
   HTTPS callback URL instead and register that exact value in Google Cloud.
5. Put the client ID and secret in the backend environment, not the frontend:

   ```dotenv
   GOOGLE_OAUTH_CLIENT_ID=your-web-client-id
   GOOGLE_OAUTH_CLIENT_SECRET=your-web-client-secret
   GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/v1/integrations/gsc/callback
   FRONTEND_BASE_URL=http://localhost:3000
   ```

6. Configure `INTEGRATION_TOKEN_ENCRYPTION_KEY` with a Fernet key for staging
   and production. Keep it stable and back it up securely; changing it makes
   previously stored OAuth tokens unreadable. Development can use the existing
   session-secret-derived key, but an explicit key is also supported.
7. The Google account authorizing the app must already have read access to the
   Search Console property for the selected business website.
8. Restart the API after changing its environment. Use **Connect GSC (OAuth)**
   in Integrations, approve access, select the verified property, then run the
   90-day sync. **Use Explicit Mock Data** remains a separate synthetic mode.

Google's current authorization and scope documentation:

- [Search Console API authorization](https://developers.google.com/webmaster-tools/v1/how-tos/authorizing)
- [Google Search Console API prerequisites](https://developers.google.com/webmaster-tools/v1/prereqs)
- [Google Auth Platform setup](https://support.google.com/cloud/answer/15544987?hl=en)

## Gemini prompt generation

Set the Gemini API key on the backend only. The configured model, timeout, and
pricing catalog are read from the existing application settings.

```dotenv
GEMINI_API_KEY=your-gemini-api-key
GEMINI_DEFAULT_MODEL=gemini-3.8-flash
AI_REQUEST_TIMEOUT_SECONDS=45
AI_PRICING_CONFIG_PATH=infra/configuration/provider_pricing.json
```

Prompt panel creation and new-version generation return a configuration error
when the key is absent. They do not silently substitute template questions.
