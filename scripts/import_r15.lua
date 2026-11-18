local HttpService = game:GetService("HttpService")

local KimodoR15 = {}

local function poseToCFrame(pose)
  assert(type(pose) == "table", "Pose entry must be a table")
  local position = pose.position
  local rotation = pose.rotation
  assert(type(position) == "table" and #position == 3, "Pose.position must be [x,y,z]")
  assert(type(rotation) == "table", "Pose.rotation must be {w,x,y,z}")
  return CFrame.new(
    position[1], position[2], position[3],
    rotation.x or 0, rotation.y or 0, rotation.z or 0, rotation.w or 1
  )
end

local function parentOf(pose)
  local parent = pose and pose.parent or nil
  if parent == "null" or parent == "nil" then
    return nil
  end
  return parent
end

local function orderedBoneNames(poses)
  local names = {}
  for name in pairs(poses) do
    names[#names + 1] = name
  end
  table.sort(names)

  local ordered = {}
  local placed = {}
  local remaining = names
  while #remaining > 0 do
    local ready = {}
    local deferred = {}
    for _, name in ipairs(remaining) do
      local parent = parentOf(poses[name])
      if parent == nil or placed[parent] then
        ready[#ready + 1] = name
      else
        deferred[#deferred + 1] = name
      end
    end
    if #ready == 0 then
      error("KimodoR15: cyclic or missing parent in pose hierarchy: " .. table.concat(deferred, ", "))
    end
    for _, name in ipairs(ready) do
      ordered[#ordered + 1] = name
      placed[name] = true
    end
    remaining = deferred
  end
  return ordered
end

function KimodoR15.decode(jsonString)
  assert(type(jsonString) == "string", "decode expects a JSON string")
  local ok, data = pcall(function()
    return HttpService:JSONDecode(jsonString)
  end)
  assert(ok, "Invalid animation JSON: " .. tostring(data))
  assert(type(data) == "table" and type(data.keyframes) == "table", "Animation JSON must contain keyframes")
  return data
end

function KimodoR15.buildKeyframeSequence(data)
  assert(type(data) == "table" and type(data.keyframes) == "table", "Expected decoded animation data")
  local sequence = Instance.new("KeyframeSequence")
  sequence.Name = "KimodoR15"

  for _, entry in ipairs(data.keyframes) do
    local keyframe = Instance.new("Keyframe")
    keyframe.Time = tonumber(entry.time) or 0
    assert(type(entry.poses) == "table", "Keyframe.poses must be a table")
    local poseMap = {}
    for _, boneName in ipairs(orderedBoneNames(entry.poses)) do
      local pose = entry.poses[boneName]
      local poseObject = Instance.new("Pose")
      poseObject.Name = boneName
      poseObject.CFrame = poseToCFrame(pose)
      local parentName = parentOf(pose)
      if parentName == nil then
        keyframe:AddPose(poseObject)
      else
        local parentPose = poseMap[parentName]
        if parentPose == nil then
          error("KimodoR15: parent pose '" .. tostring(parentName) .. "' for '" .. boneName .. "' is missing from keyframe " .. tostring(entry.time))
        end
        parentPose:AddSubPose(poseObject)
      end
      poseMap[boneName] = poseObject
    end
    sequence:AddKeyframe(keyframe)
  end

  return sequence
end

function KimodoR15.buildAnimation(data, animationId)
  local sequence = KimodoR15.buildKeyframeSequence(data)
  local animation = Instance.new("Animation")
  animation.Name = sequence.Name

  if type(animationId) == "string" and animationId ~= "" then
    animation.AnimationId = animationId
  else
    warn("KimodoR15: AnimationId missing. Export the returned KeyframeSequence to an .anim asset, upload it, then set Animation.AnimationId before loading into an Animator.")
  end

  return animation, sequence
end

function KimodoR15.fromJSON(jsonString, animationId)
  return KimodoR15.buildAnimation(KimodoR15.decode(jsonString), animationId)
end

return KimodoR15
