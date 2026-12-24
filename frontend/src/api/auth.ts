import { api } from '@/lib/api'
import type { RegisterRequest, Token, UserPreferences, UserRead } from '@/types/api'

export const authApi = {
  /**
   * OAuth2 password flow — the backend expects form-encoded fields with
   * `username` carrying the email. Sent without a Bearer header.
   */
  async login(email: string, password: string): Promise<Token> {
    const form = new URLSearchParams()
    form.set('username', email)
    form.set('password', password)
    const { data } = await api.post<Token>('/auth/login', form, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    })
    return data
  },

  async register(payload: RegisterRequest): Promise<UserRead> {
    const { data } = await api.post<UserRead>('/auth/register', payload)
    return data
  },

  /** Revoke the server-side session and clear the refresh cookie. */
  async logout(): Promise<void> {
    await api.post('/auth/logout', null)
  },

  /** Ask for a reset link by email. Succeeds whether or not the account exists. */
  async forgotPassword(email: string): Promise<void> {
    await api.post('/auth/forgot-password', { email })
  },

  /** Choose a new password with the token from a reset link. */
  async resetPassword(token: string, password: string): Promise<void> {
    await api.post('/auth/reset-password', { token, password })
  },

  /** Ends every session, so it returns the token for this one's replacement. */
  async changePassword(currentPassword: string, password: string): Promise<Token> {
    const { data } = await api.post<Token>('/auth/change-password', {
      current_password: currentPassword,
      new_password: password,
    })
    return data
  },

  async me(): Promise<UserRead> {
    const { data } = await api.get<UserRead>('/auth/me')
    return data
  },

  async updatePreferences(preferences: UserPreferences): Promise<UserRead> {
    const { data } = await api.patch<UserRead>('/auth/me/preferences', { preferences })
    return data
  },
}
