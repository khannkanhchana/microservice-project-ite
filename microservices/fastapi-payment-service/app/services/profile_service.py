from app.core.exceptions import Problem
from app.schemas.checkout import Profile


class Profiles:
    """The customer's profile lives in customer-service. Name and email come from iam-service, not the website."""

    def __init__(self, iam, customers):
        self.iam, self.customers = iam, customers

    async def identity(self, customer, token):
        user = await self.iam.user(token)
        if user.sub != customer:
            raise Problem(401, "Invalid or expired login")
        return user

    async def get(self, customer, token):
        saved = await self.customers.get(customer)
        if saved:
            return self.view(saved)
        user = await self.identity(customer, token)
        return Profile(username=user.preferred_username, given_name=user.given_name, family_name=user.family_name,
                       email=user.email, phone_number=None)

    async def register(self, customer, token, phone):
        user = await self.identity(customer, token)
        # customer-service requires both names, but users of social login may lack one.
        name = user.given_name or user.preferred_username
        return self.view(await self.customers.register(customer, {
            "username": user.preferred_username, "givenName": name, "familyName": user.family_name or name,
            "email": user.email, "phoneNumber": phone}))

    @staticmethod
    def view(saved):
        return Profile(username=saved.username, given_name=saved.givenName, family_name=saved.familyName,
                       email=saved.email, phone_number=saved.phoneNumber)
