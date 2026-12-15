import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { addDays, formatShortDate, todayKey } from '../format'
import { DEPARTMENT, fakeBackend, renderApp, signIn } from './backend'

// The first two weeks after the 28 days that the web backend opens by itself
const FROM = addDays(todayKey(), 28)
const TO = addDays(todayKey(), 41)
const RANGE = `${formatShortDate(FROM)} – ${formatShortDate(TO)}`

function backend(created: number) {
  return fakeBackend({
    ...signIn(DEPARTMENT),
    'GET /doctors/me/schedule': () => [
      { weekday: 0, start_time: '08:00:00', end_time: '12:00:00' },
    ],
    'POST /doctors/me/slots/generate': () => ({ created }),
  })
}

describe('working calendar', () => {
  it('offers the days after the weeks that open by themselves', async () => {
    const calls = backend(200)
    renderApp('/calisma-takvimi')
    const user = userEvent.setup()

    expect(
      await screen.findByText(/Önümüzdeki dört haftanın slotları kendiliğinden açılır/),
    ).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Slotları aç' }))

    expect(await screen.findByText(`${RANGE} arasında 200 yeni slot oluşturuldu.`)).toBeVisible()
    expect(calls.find((call) => call.method === 'POST')?.body).toEqual({
      date_from: FROM,
      date_to: TO,
    })
  })

  it('says so when the range has no slot to open', async () => {
    backend(0)
    renderApp('/calisma-takvimi')
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Slotları aç' }))

    expect(await screen.findByText(`${RANGE} arasında açılacak yeni slot yok.`)).toBeVisible()
  })
})
