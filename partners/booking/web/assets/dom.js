// Booking page helpers: the shared partner helpers plus BKG-OPS-002 reasons in plain words.
import { errorShower, explainer, formData, get, h, post } from "/common/partner-dom.js";

export { formData, get, h, post };

// BKG-OPS-002 refusal reasons in plain words.
const REASONS = {
  unknown_service: "Pick a service.",
  category_not_allowed: "That service isn't offered for that choice. Pick another.",
  bad_date: "Use a valid date.",
  bad_range: "The end date must be on or after the start date.",
  range_too_long: "Search at most 28 days at a time.",
  date_out_of_range: "That's outside the dates we take bookings for.",
  bad_time: "Use a time like 15:30.",
  bad_max: "Something went wrong with the search. Please try again.",
  slot_unavailable: "Sorry, that time has just gone. Please pick another.",
  too_little_notice: "That time is too soon to book. Please pick a later one.",
  closed_date: "We're closed that day.",
  nights_out_of_range: "That number of nights isn't available.",
  bad_nights: "Enter a number of nights.",
  not_changeover_day: "Stays can't start on that day.",
  no_places_left: "Sorry, that session is full.",
  age_required: "Enter the child's age.",
  age_out_of_range: "This is for a different age group.",
  bad_age: "Enter an age from 0 to 17.",
  bad_name: "Enter your full name (up to 60 characters).",
  bad_email: "Enter a valid email address.",
  bad_phone: "Enter a phone number with 10 to 13 digits, or leave it blank.",
  notes_too_long: "Notes can be up to 200 characters.",
  bad_price: "Something went wrong with the price. Please search again.",
  price_changed: "The price has changed. Please search again.",
  hold_expired: "This hold has expired. Ask again for a new time.",
  hold_unknown: "This hold has expired. Ask again for a new time.",
  hold_used: "This hold has already been used.",
  not_found: "We couldn't find a booking with that reference and last name.",
  already_cancelled: "That booking is already cancelled.",
};

export const explain = explainer(REASONS);
export const showError = errorShower(explain);
