from twilio.rest import Client

Client().messages.create(to="+15550100", body="hi")
