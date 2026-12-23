"""Little-endian AC 1.16 and CSP Custom AI v0 wire layouts (4-byte alignment)."""
import struct

WHEELS = ('FL','FR','RL','RR')

class Layout:
    def __init__(self, definitions):
        self.fields = []
        fmt = '<'
        for token in definitions.split():
            name, _, kind = token.partition(':')
            if name == '_':
                fmt += kind
                continue
            if kind in ('xyz','wheel','pair','five','patch'):
                axes = dict(xyz='xyz',wheel=WHEELS,pair=('front','rear'),five=range(5),
                            patch=[w+'.'+a for w in WHEELS for a in 'xyz'])[kind]
                self.fields.extend(f'{name}.{a}' for a in axes)
                fmt += str(len(axes))+'f'
            else:
                self.fields.append(name)
                fmt += kind or 'f'
        self.wire = struct.Struct(fmt)
        self.size = self.wire.size
        assert len(self.fields)==len(set(self.fields))==len(self.wire.unpack(bytes(self.size)))

    def values(self, data):
        return [x.decode('utf-16-le',errors='replace').partition('\0')[0] if isinstance(x,bytes) else x
                for x in self.wire.unpack(data)]

    def decode(self, data):
        return dict(zip(self.fields,self.values(data)))

PHYSICS=Layout("""
packet:i gas brake fuel gear:i rpm:i steer speedKmh velocity:xyz accG:xyz wheelSlip:wheel
wheelLoad:wheel pressure:wheel wheelAngularSpeed:wheel tyreWear:wheel tyreDirtyLevel:wheel
tyreCoreTemperature:wheel camberRad:wheel suspensionTravel:wheel drs tc heading pitch roll cgHeight
carDamage:five tyresOut:i pitLimiter:i abs kersCharge kersInput autoShifter:i rideHeight:pair
turboBoost ballast airDensity airTemp roadTemp localAngularVelocity:xyz finalFF performanceMeter
engineBrake:i ersRecoveryLevel:i ersPowerLevel:i ersHeatCharging:i ersIsCharging:i kersCurrentKJ
drsAvailable:i drsEnabled:i brakeTemp:wheel clutch tyreTempI:wheel tyreTempM:wheel tyreTempO:wheel
isAIControlled:i tyreContactPoint:patch tyreContactNormal:patch tyreContactHeading:patch brakeBias localVelocity:xyz
""")
GRAPHICS=Layout("""
packet:i status:i session:i currentTime:30s lastTime:30s bestTime:30s split:30s completedLaps:i
position:i currentTimeMs:i lastTimeMs:i bestTimeMs:i sessionTimeLeft distanceTraveled isInPit:i
currentSectorIndex:i lastSectorTime:i numberOfLaps:i tyreCompound:66s _:2x replayTimeMultiplier
normalizedCarPosition carCoordinates:xyz penaltyTime flag:i idealLineOn:i isInPitLane:i surfaceGrip
mandatoryPitDone:i windSpeed windDirection
""")
STATIC=Layout("""
smVersion:30s acVersion:30s numberOfSessions:i numCars:i carModel:66s track:66s playerName:66s
playerSurname:66s playerNick:66s _:2x sectorCount:i maxTorque maxPower maxRpm:i maxFuel
suspensionMaxTravel:wheel tyreRadius:wheel maxTurboBoost airTemp roadTemp penaltiesEnabled:i
aidFuelRate aidTireRate aidMechanicalDamage aidAllowTyreBlankets:i aidStability aidAutoClutch:i
aidAutoBlip:i hasDRS:i hasERS:i hasKERS:i kersMaxJ engineBrakeSettingsCount:i ersPowerControllerCount:i
trackSplineLength trackConfiguration:66s _:2x ersMaxJ isTimedRace:i hasExtraLap:i carSkin:66s _:2x
reversedGridPositions:i pitWindowStart:i pitWindowEnd:i
""")
WHEEL_FIELDS="""position:xyz contactPoint:xyz contactNormal:xyz look:xyz side:xyz velocity:xyz
slipRatio load pressure angularVelocity wear dirtyLevel coreTemperature camberRad discTemperature slip slipAngleDeg ndSlip"""
CAR=Layout("""packet:i gas brake clutch steer handbrake fuel gear:i rpm speedKmh velocity:xyz accG:xyz
look:xyz up:xyz position:xyz localVelocity:xyz localAngularVelocity:xyz cgHeight damage:five """ +
' '.join(w+'.'+k for w in WHEELS for k in WHEEL_FIELDS.split())+"""
 turboBoost finalFF finalPureFF pitLimiter:B absActive:B tcActive:B _:x lapTimeMs:I bestLapTimeMs:I
drivetrainTorque splinePosition collisionDepth collisionCounter:I wheelsValidSurface:I""")
PUBLIC=Layout("""packet:i steer rpm splinePosition speedKmh velocity:xyz accG:xyz look:xyz up:xyz
position:xyz damage:five braking:B _:3x""")
INPUT=Layout("""gas brake clutch steer handbrake gearUp:B gearDown:B drs:B kers:B brakeBalanceUp:B
brakeBalanceDown:B absUp:B absDown:B tcUp:B tcDown:B turboUp:B turboDown:B engineBrakeUp:B
engineBrakeDown:B mgukDeliveryUp:B mgukDeliveryDown:B mgukRecoveryUp:B mgukRecoveryDown:B
mguhMode:B headlights:B teleportTo:B autoclutchStart:B autoclutchChange:B autoblip:B
teleportPosition:xyz teleportDirection:xyz autoshift:B _:3x""")
NATIVE={'physics':PHYSICS,'graphics':GRAPHICS,'static':STATIC}
LAYOUTS={**NATIVE,'car':CAR,'public':PUBLIC,'input':INPUT}
