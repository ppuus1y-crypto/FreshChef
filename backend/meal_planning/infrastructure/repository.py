"""SQLAlchemy adapter for the MealPlan aggregate."""
from datetime import timedelta
from sqlalchemy import delete, select, func
from ...kernel.clock import today_tw
from ...kernel.errors import DomainError

from ..domain.meal_plan import HISTORY_LIMIT, MealPlan
from .models import WeeklyMealDay, WeeklyMealPlan, WeeklyPlanAssignment, WeeklyPlanCounter


class SqlMealPlanRepository:
    def __init__(self, session):
        self.session = session

    def find_id_by_signature(self, owner_id, signature):
        return self.session.scalar(select(WeeklyMealPlan.id).where(
            WeeklyMealPlan.user_id == owner_id, WeeklyMealPlan.draft_signature == signature))

    def add(self, plan: MealPlan):
        # Both save paths already hold the owner row lock.
        self.make_room(plan.owner_id)
        counter = self.session.get(WeeklyPlanCounter, plan.owner_id)
        if counter is None:
            counter = WeeklyPlanCounter(user_id=plan.owner_id, last_number=0)
            self.session.add(counter)
        counter.last_number += 1
        row = WeeklyMealPlan(plan_number=counter.last_number, user_id=plan.owner_id, week_start=plan.week_start, budget=plan.budget, people=plan.people,
                             scope=plan.scope, estimated_total=plan.estimated_total, days=plan.days,
                             purchases=plan.purchases, draft_signature=plan.draft_signature)
        self.session.add(row)
        self.session.flush()
        self.session.add_all(WeeklyMealDay(plan_id=row.id, day=d["day"], meal=d) for d in plan.days)
        self.session.flush()
        if row.week_start:
            self.assign_week(row, row.week_start)
        plan.id = row.id
        return plan

    def row(self, plan_id):
        """The stored row with server defaults (created_at) loaded, for serializers."""
        row = self.session.get(WeeklyMealPlan, plan_id)
        self.session.refresh(row)
        return row

    def make_room(self, owner_id):
        # Decide before replacing the target week: its current plan is protected too.
        today = today_tw()
        monday = today - timedelta(days=today.weekday())
        rows = self.session.execute(
            select(WeeklyMealPlan.id, func.max(WeeklyPlanAssignment.week_start))
            .outerjoin(WeeklyPlanAssignment, WeeklyPlanAssignment.plan_id == WeeklyMealPlan.id)
            .where(WeeklyMealPlan.user_id == owner_id)
            .group_by(WeeklyMealPlan.id)
            .order_by(WeeklyMealPlan.created_at, WeeklyMealPlan.id)
        ).all()
        needed = len(rows) - HISTORY_LIMIT + 1
        if needed <= 0:
            return
        eligible = [ident for ident, last in rows if last is None]
        eligible.extend(ident for ident, last in rows if last and last < monday)
        if len(eligible) < needed:
            raise DomainError("已滿 30 筆，所有計畫都用於本週或未來週次。請先取消套用或手動刪除計畫。",
                              status=409, code="PLAN_HISTORY_FULL")
        self.session.execute(delete(WeeklyMealPlan).where(
            WeeklyMealPlan.user_id == owner_id, WeeklyMealPlan.id.in_(eligible[:needed])))

    def assigned_weeks(self, owner_id, plan_id):
        return list(self.session.scalars(select(WeeklyPlanAssignment.week_start).where(
            WeeklyPlanAssignment.user_id == owner_id, WeeklyPlanAssignment.plan_id == plan_id
        ).order_by(WeeklyPlanAssignment.week_start)))

    def unassign(self, owner_id, plan_id, start):
        return self.session.execute(delete(WeeklyPlanAssignment).where(
            WeeklyPlanAssignment.user_id == owner_id, WeeklyPlanAssignment.plan_id == plan_id,
            WeeklyPlanAssignment.week_start == start)).rowcount

    def assign_week(self, row, week_start):
        # The caller holds the member lock and has verified ownership.
        self.session.merge(WeeklyPlanAssignment(user_id=row.user_id, week_start=week_start, plan_id=row.id))

    def latest_id_for_week(self, owner_id, week_start):
        assigned = self.session.scalar(select(WeeklyMealPlan.id).join(
            WeeklyPlanAssignment, WeeklyPlanAssignment.plan_id == WeeklyMealPlan.id).where(
            WeeklyPlanAssignment.user_id == owner_id, WeeklyPlanAssignment.week_start == week_start,
            WeeklyMealPlan.user_id == owner_id))
        return assigned

    def recent(self, owner_id):
        query = (select(WeeklyMealPlan.id, WeeklyMealPlan.week_start, WeeklyMealPlan.created_at,
                        WeeklyMealPlan.people, WeeklyMealPlan.budget, WeeklyMealPlan.plan_number)
                 .where(WeeklyMealPlan.user_id == owner_id)
                 .order_by(WeeklyMealPlan.created_at.desc(), WeeklyMealPlan.id.desc()).limit(HISTORY_LIMIT))
        return [dict(id=r.id, plan_number=r.plan_number, week_start=r.week_start, created_at=r.created_at, people=r.people, budget=float(r.budget) if r.budget is not None else None)
                for r in self.session.execute(query)]
