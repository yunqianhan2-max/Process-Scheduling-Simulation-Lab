import math
import random
from dataclasses import dataclass, replace
from fractions import Fraction


@dataclass(frozen=True)
class PSOConfig:
    particle_count: int = 12
    update_rounds: int = 20
    inertia: float = 0.7
    cognitive: float = 1.5
    social: float = 1.5
    position_min: float = 0.0
    position_max: float = 1.0
    initial_velocity_min: float = -0.2
    initial_velocity_max: float = 0.2

    def validate(self) -> None:
        if isinstance(self.particle_count, bool) or not isinstance(self.particle_count, int) or self.particle_count < 1:
            raise ValueError("particle_count must be a positive integer")
        if isinstance(self.update_rounds, bool) or not isinstance(self.update_rounds, int) or self.update_rounds < 1:
            raise ValueError("update_rounds must be a positive integer")
        values = (
            self.inertia,
            self.cognitive,
            self.social,
            self.position_min,
            self.position_max,
            self.initial_velocity_min,
            self.initial_velocity_max,
        )
        if any(not math.isfinite(value) for value in values):
            raise ValueError("PSO parameters must be finite")
        if self.inertia < 0 or self.cognitive < 0 or self.social < 0:
            raise ValueError("PSO coefficients must be non-negative")
        if self.position_min >= self.position_max:
            raise ValueError("position_min must be smaller than position_max")
        if self.initial_velocity_min > self.initial_velocity_max:
            raise ValueError("initial_velocity_min must not exceed initial_velocity_max")


@dataclass(frozen=True)
class Particle:
    index: int
    position: float
    velocity: float
    best_position: float | None = None
    best_cost: Fraction | None = None


def expected_evaluations(config: PSOConfig) -> int:
    config.validate()
    return config.particle_count * (config.update_rounds + 1)


def _uniform(rng: random.Random, low: float, high: float) -> float:
    return low + (high - low) * rng.random()


def initialize_swarm(rng: random.Random, config: PSOConfig) -> list[Particle]:
    config.validate()
    return [
        Particle(
            index=index,
            position=_uniform(rng, config.position_min, config.position_max),
            velocity=_uniform(rng, config.initial_velocity_min, config.initial_velocity_max),
        )
        for index in range(config.particle_count)
    ]


def update_particle(
    particle: Particle,
    global_best_position: float,
    rng: random.Random,
    config: PSOConfig,
) -> Particle:
    config.validate()
    if not config.position_min <= particle.position <= config.position_max:
        raise ValueError("particle position must be within configured bounds")
    if not config.position_min <= global_best_position <= config.position_max:
        raise ValueError("global best position must be within configured bounds")
    if particle.best_position is None:
        raise ValueError("particle must have an evaluated personal best before moving")

    r_personal = rng.random()
    r_global = rng.random()
    velocity = (
        config.inertia * particle.velocity
        + config.cognitive * r_personal * (particle.best_position - particle.position)
        + config.social * r_global * (global_best_position - particle.position)
    )
    position = particle.position + velocity
    if position < config.position_min:
        position = config.position_min
        velocity = 0.0
    elif position > config.position_max:
        position = config.position_max
        velocity = 0.0
    return replace(particle, position=position, velocity=velocity)


def record_evaluation(particle: Particle, cost: Fraction) -> Particle:
    if not isinstance(cost, Fraction) or cost < 0:
        raise ValueError("cost must be a non-negative Fraction")
    improves = (
        particle.best_cost is None
        or cost < particle.best_cost
        or (cost == particle.best_cost and particle.position < particle.best_position)
    )
    if improves:
        return replace(particle, best_position=particle.position, best_cost=cost)
    return particle


def best_particle(particles: list[Particle]) -> Particle:
    if not particles or any(particle.best_cost is None for particle in particles):
        raise ValueError("best particle requires evaluated particles")
    return min(
        particles,
        key=lambda particle: (particle.best_cost, particle.best_position, particle.index),
    )
