import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { addDays, formatLongDate, todayKey, weekStart } from '../format'
import type { Appointment, Slot } from '../types'
import { PATIENT, PATIENT_NUMBER, fakeBackend, renderApp, signIn } from './backend'

// The week the booking opens with: this week, or the next one on a weekend
const MONDAY = (() => {
  const monday = weekStart(todayKey())
  return todayKey() >= addDays(monday, 5) ? addDays(monday, 7) : monday
})()
const TUESDAY = addDays(MONDAY, 1)

const at = (day: string, clock: string) => new Date(`${day}T${clock}:00+03:00`).toISOString()

function slot(id: number, day: string, clock: string, extra: Partial<Slot> = {}): Slot {
  const start = at(day, clock)
  return {
    id,
    start_at: start,
    end_at: new Date(new Date(start).getTime() + 12 * 60_000).toISOString(),
    available: true,
    booked_by_me: false,
    ...extra,
  }
}

const FREE = slot(11, MONDAY, '08:00')
const FULL = slot(12, MONDAY, '08:12', { available: false })
const MINE = slot(13, TUESDAY, '08:00', { available: false, booked_by_me: true })
const SLOTS = [FREE, FULL, MINE]

function booked(slotId: number): Appointment {
  const chosen = SLOTS.find((s) => s.id === slotId)!
  return {
    id: 42,
    slot_id: slotId,
    start_at: chosen.start_at,
    end_at: chosen.end_at,
    appointment_date: MONDAY,
    booking_date: todayKey(),
    attended: null,
  }
}

function backend(
  book: (body: unknown) => unknown = (body) => booked((body as { slot_id: number }).slot_id),
) {
  return fakeBackend({
    ...signIn(PATIENT),
    'GET /slots': (_, url) => (url.searchParams.get('date_from') === MONDAY ? SLOTS : []),
    'POST /appointments': book,
  })
}

const cell = (day: string, clock: string) =>
  screen.getByRole('button', { name: new RegExp(`^${formatLongDate(day)} ${clock}:`) })

async function openBooking() {
  const user = userEvent.setup()
  renderApp('/randevu-al')
  await screen.findByRole('group', { name: 'Haftalık takvim' })
  return user
}

describe('booking', () => {
  it('shows the week of the department with free, full, own and closed times only', async () => {
    const calls = backend()
    await openBooking()

    expect(cell(MONDAY, '08:00')).toHaveAccessibleName(`${formatLongDate(MONDAY)} 08:00: Müsait`)
    expect(cell(MONDAY, '08:00')).toBeEnabled()
    expect(cell(MONDAY, '08:12')).toHaveAccessibleName(`${formatLongDate(MONDAY)} 08:12: Dolu`)
    expect(cell(MONDAY, '08:12')).toBeDisabled()
    expect(cell(TUESDAY, '08:00')).toHaveTextContent('Randevum')
    expect(cell(TUESDAY, '08:12')).toHaveAccessibleName(`${formatLongDate(TUESDAY)} 08:12: Kapalı`)
    // Nothing about extra appointments, risks or doctors reaches the patient
    expect(document.body.textContent).not.toMatch(/Ek randevu|risk|\bHekim\b|Branş/i)
    expect(calls.find((c) => c.path === '/slots')?.search).toBe(
      `?date_from=${MONDAY}&date_to=${addDays(MONDAY, 4)}`,
    )
  })

  it('books a free time after confirming the summary', async () => {
    const calls = backend()
    const user = await openBooking()

    await user.click(cell(MONDAY, '08:00'))
    const side = screen.getByRole('complementary', { name: 'Randevu özeti' })
    expect(within(side).getByText(`Hasta ${PATIENT_NUMBER}`)).toBeVisible()
    expect(within(side).getByText(/Aile Hekimliği/)).toBeVisible()
    await user.click(within(side).getByRole('button', { name: 'Randevuyu onayla' }))

    expect(await within(side).findByRole('heading', { name: 'Randevunuz alındı ✓' })).toBeVisible()
    expect(within(side).getByText('R-000042')).toBeVisible()
    expect(calls.find((c) => c.method === 'POST' && c.path === '/appointments')?.body).toEqual({
      slot_id: FREE.id,
    })
    // The week is read again after booking
    expect(calls.filter((c) => c.path === '/slots')).toHaveLength(2)
  })

  it('shows a short message when the time is no longer free', async () => {
    backend(() => ({ status: 409, body: { detail: 'Slot is not available' } }))
    const user = await openBooking()

    await user.click(cell(MONDAY, '08:00'))
    await user.click(screen.getByRole('button', { name: 'Randevuyu onayla' }))

    expect(await screen.findByText('Bu saat dolu, başka bir saat seçin.')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Randevunuz alındı ✓' })).not.toBeInTheDocument()
  })

  it('explains that a patient books one appointment per day', async () => {
    backend(() => ({
      status: 409,
      body: { detail: 'You already have an appointment on this day' },
    }))
    const user = await openBooking()

    await user.click(cell(MONDAY, '08:00'))
    await user.click(screen.getByRole('button', { name: 'Randevuyu onayla' }))

    expect(
      await screen.findByText(
        'Bu gün için zaten bir randevunuz var. Aynı gün yalnızca bir randevu alabilirsiniz.',
      ),
    ).toBeInTheDocument()
  })

  it('clears the error of a refused booking when the next booking succeeds', async () => {
    let refuse = true
    backend((body) =>
      refuse
        ? { status: 409, body: { detail: 'You already have an appointment on this day' } }
        : booked((body as { slot_id: number }).slot_id),
    )
    const user = await openBooking()
    const refused =
      'Bu gün için zaten bir randevunuz var. Aynı gün yalnızca bir randevu alabilirsiniz.'

    await user.click(cell(MONDAY, '08:00'))
    await user.click(screen.getByRole('button', { name: 'Randevuyu onayla' }))
    expect(await screen.findByText(refused)).toBeInTheDocument()

    refuse = false
    await user.click(cell(MONDAY, '08:00'))
    expect(screen.queryByText(refused)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Randevuyu onayla' }))

    expect(await screen.findByRole('heading', { name: 'Randevunuz alındı ✓' })).toBeVisible()
    expect(screen.queryByText(refused)).not.toBeInTheDocument()
  })

  it('shows a refused booking in the summary, not at the top of the page', async () => {
    backend(() => ({ status: 409, body: { detail: 'Slot is not available' } }))
    const user = await openBooking()

    await user.click(cell(MONDAY, '08:00'))
    await user.click(screen.getByRole('button', { name: 'Randevuyu onayla' }))

    const side = screen.getByRole('complementary', { name: 'Randevu özeti' })
    const alert = await within(side).findByRole('alert')
    expect(alert).toHaveTextContent('Bu saat dolu, başka bir saat seçin.')
    expect(screen.getAllByRole('alert')).toHaveLength(1)

    await user.click(within(alert).getByRole('button', { name: 'Kapat' }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('marks the other times of a day with an own booking as not available', async () => {
    const sameDay = slot(14, TUESDAY, '08:12')
    fakeBackend({
      ...signIn(PATIENT),
      'GET /slots': (_, url) =>
        url.searchParams.get('date_from') === MONDAY ? [...SLOTS, sameDay] : [],
    })
    await openBooking()

    expect(cell(TUESDAY, '08:12')).toHaveAccessibleName(
      `${formatLongDate(TUESDAY)} 08:12: Müsait değil, bu gün randevunuz var`,
    )
    expect(cell(TUESDAY, '08:12')).toBeDisabled()
    expect(cell(TUESDAY, '08:12')).toHaveTextContent('')
    expect(cell(MONDAY, '08:00')).toBeEnabled()
    expect(
      screen.getByText(
        'Randevunuz olan günün diğer saatleri alınamaz. Aynı gün yalnızca bir randevu alabilirsiniz.',
      ),
    ).toBeVisible()
  })

  it('opens the first week that has a free time', async () => {
    const nextMonday = addDays(MONDAY, 7)
    const later = slot(21, nextMonday, '09:00')
    const calls = fakeBackend({
      ...signIn(PATIENT),
      'GET /slots': (_, url) => {
        const from = url.searchParams.get('date_from')
        // This week has only a full time and a day with an own booking
        if (from === MONDAY) return [FULL, MINE, slot(14, TUESDAY, '08:12')]
        return from === nextMonday ? [later] : []
      },
    })
    await openBooking()

    expect(cell(nextMonday, '09:00')).toBeEnabled()
    expect(screen.getByRole('button', { name: '‹ Önceki hafta' })).toBeEnabled()
    expect(calls.filter((c) => c.path === '/slots').map((c) => c.search)).toEqual([
      `?date_from=${MONDAY}&date_to=${addDays(MONDAY, 4)}`,
      `?date_from=${nextMonday}&date_to=${addDays(nextMonday, 4)}`,
    ])
  })

  it('keeps the week buttons off until the first week with a free time is found', async () => {
    const nextMonday = addDays(MONDAY, 7)
    let answerFirstWeek = () => {}
    const firstWeek = new Promise<void>((resolve) => {
      answerFirstWeek = resolve
    })
    const calls = fakeBackend({
      ...signIn(PATIENT),
      'GET /slots': async (_, url) => {
        const from = url.searchParams.get('date_from')
        if (from === MONDAY) {
          // A slow answer: this week has no free time
          await firstWeek
          return [FULL]
        }
        return from === nextMonday ? [slot(21, nextMonday, '09:00')] : []
      },
    })
    const user = userEvent.setup()
    renderApp('/randevu-al')

    const next = await screen.findByRole('button', { name: 'Sonraki hafta ›' })
    expect(next).toBeDisabled()
    expect(screen.getByRole('button', { name: '‹ Önceki hafta' })).toBeDisabled()

    answerFirstWeek()
    await screen.findByRole('group', { name: 'Haftalık takvim' })
    expect(cell(nextMonday, '09:00')).toBeEnabled()
    await user.click(next)

    expect(await screen.findByText('Bu hafta için açık saat yok.')).toBeVisible()
    expect(calls.at(-1)?.search).toBe(
      `?date_from=${addDays(MONDAY, 14)}&date_to=${addDays(MONDAY, 18)}`,
    )
  })

  it('opens this week when no week has a free time', async () => {
    const calls = fakeBackend({
      ...signIn(PATIENT),
      'GET /slots': (_, url) => (url.searchParams.get('date_from') === MONDAY ? [FULL] : []),
    })
    await openBooking()

    expect(cell(MONDAY, '08:12')).toBeDisabled()
    expect(screen.getByRole('button', { name: '‹ Önceki hafta' })).toBeDisabled()
    expect(calls.filter((c) => c.path === '/slots')).toHaveLength(8)
  })

  it('lists a week with 12- and 15-minute days in time order', async () => {
    // Days opened before the 12-minute default keep their 15-minute slots for a while
    fakeBackend({
      ...signIn(PATIENT),
      'GET /slots': (_, url) =>
        url.searchParams.get('date_from') === MONDAY
          ? [
              slot(31, MONDAY, '08:00'),
              slot(32, MONDAY, '08:12'),
              slot(33, MONDAY, '08:24'),
              slot(41, TUESDAY, '08:00'),
              slot(42, TUESDAY, '08:15'),
            ]
          : [],
    })
    await openBooking()

    const rows = [...document.querySelectorAll('.wk .t')].map((time) => time.textContent)
    expect(rows).toEqual(['08:00', '08:12', '08:15', '08:24'])
    expect(cell(MONDAY, '08:12')).toBeEnabled()
    expect(cell(MONDAY, '08:15')).toHaveAccessibleName(`${formatLongDate(MONDAY)} 08:15: Kapalı`)
    expect(cell(TUESDAY, '08:15')).toBeEnabled()
    expect(cell(TUESDAY, '08:12')).toHaveAccessibleName(`${formatLongDate(TUESDAY)} 08:12: Kapalı`)
  })

  it('browses the following weeks but not the past', async () => {
    const calls = backend()
    const user = await openBooking()

    expect(screen.getByRole('button', { name: '‹ Önceki hafta' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Sonraki hafta ›' }))

    expect(await screen.findByText('Bu hafta için açık saat yok.')).toBeVisible()
    expect(calls.at(-1)?.search).toBe(
      `?date_from=${addDays(MONDAY, 7)}&date_to=${addDays(MONDAY, 11)}`,
    )
  })
})
