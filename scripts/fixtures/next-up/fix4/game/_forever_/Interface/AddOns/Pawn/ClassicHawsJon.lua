-- Numbers only: the Paladin Retribution stat weights (Forever scale) from Pawn's ClassicHawsJon.lua, Pawn by Vger-Azjol-Nerub, scales curated by HawsJon; not Pawn's code.
function PawnClassicScaleProvider_AddScales()
	if PawnCore.IsClassic or PawnCore.IsForever then
		HitRatingPer = 9.37931
		CritRatingPer = 8.5
		DefenseRatingPer = 1.5
	else
		HitRatingPer = 1
		CritRatingPer = 1
		DefenseRatingPer = 1
	end

	if PawnCore.IsClassic then
		PawnAddPluginScaleFromTemplate(
			ScaleProviderName,
			2, -- Paladin
			3, -- Retribution
			{ Strength=9, Dps=0 }
		)
	elseif PawnCore.IsForever then ------------------------------------------------------------
		PawnAddPluginScaleFromTemplate(
			ScaleProviderName,
			2, -- Paladin
			3, -- Retribution
			{ Strength=1, Agility=0.4, Dps=0, MeleeDps=6, RangedDps=0, Ap=0.45, HitRating=HitRatingPer*0.84, CritRating=CritRatingPer*0.7,
			Intellect=0.6, Mana=0.032, Spirit=0.05, Mp5=1, Healing=0, SpellDamage=0.5, HolySpellDamage=0.5, SpellPower=0,
			Stamina=0.3, Health=0.03, Hp5=1, Armor=0.005, DefenseRating=DefenseRatingPer*0.05, ResilienceRating=0.2, }
		)
	elseif PawnCore.IsWrath then ------------------------------------------------------------
		PawnAddPluginScaleFromTemplate(
			ScaleProviderName,
			2, -- Paladin
			3, -- Retribution
			{ Strength=7 }
		)
	end
end
