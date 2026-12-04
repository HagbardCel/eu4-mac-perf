// Bounded P-code execution of one original function or instruction window.
// Headless must pass -noanalysis -readOnly. The result is an
// emulated-original observation: it is not a native execution or live evidence.
//@category EU4.RE
import com.google.gson.*;
import ghidra.app.emulator.EmulatorHelper;
import ghidra.app.script.GhidraScript;
import ghidra.framework.Application;
import ghidra.program.model.address.Address;
import ghidra.program.model.mem.MemoryBlock;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class EmulateFunction extends GhidraScript {

    private static final Set<String> REGISTERS = Set.of(
            "RAX", "RBX", "RCX", "RDX", "RSI", "RBP",
            "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15");
    private static final int MAX_SCRATCH = 0x10000;
    private static final int MAX_STEPS_LIMIT = 4096;
    private static final long STACK_RESERVE = 0x2000;
    private long imageBase;

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 2) {
            throw new IllegalArgumentException(
                    "usage: EmulateFunction.java <request.json> <response.json>");
        }
        JsonObject request = JsonParser.parseString(
                Files.readString(Path.of(args[0]))).getAsJsonObject();
        imageBase = currentProgram.getImageBase().getOffset();
        JsonObject out = identity();
        try {
            JsonObject result = emulate(request);
            out.addProperty("status", result.get("status").getAsString());
            out.add("result", result);
        } catch (IllegalArgumentException exception) {
            out.addProperty("status", "invalid_request");
            out.addProperty("detail", exception.getMessage());
        } catch (Exception exception) {
            out.addProperty("status", "unavailable");
            out.addProperty("detail", exception.toString());
        }
        Files.writeString(Path.of(args[1]), out.toString(), StandardCharsets.UTF_8);
    }

    private JsonObject identity() {
        return obj("program_name", currentProgram.getName(),
                "image_base", imageBase,
                "executable_sha256", currentProgram.getExecutableSHA256(),
                "ghidra_version", Application.getApplicationVersion());
    }

    private JsonObject emulate(JsonObject request) throws Exception {
        long entryRva = rva(request, "entry_rva");
        long endRva = rva(request, "end_rva");
        if (endRva <= entryRva || endRva - entryRva > 0x10000) {
            throw new IllegalArgumentException("end_rva must follow entry_rva in one bounded window");
        }
        int scratchSize = integer(request, "scratch_size", 1, MAX_SCRATCH);
        int maxSteps = integer(request, "max_steps", 1, MAX_STEPS_LIMIT);
        int multiplier = integer(request, "pattern_multiplier", 0, 255);
        int increment = integer(request, "pattern_increment", 0, 255);
        Address entry = toAddr(imageBase + entryRva);
        Address end = toAddr(imageBase + endRva);
        if (!executable(entry) || !executable(end)) {
            throw new IllegalArgumentException("the declared window is not executable");
        }
        MemoryBlock scratchBlock = null;
        long need = align(scratchSize, 16) + STACK_RESERVE;
        for (MemoryBlock block : currentProgram.getMemory().getBlocks()) {
            if (!block.isWrite() || block.getSize() < need) continue;
            if (scratchBlock == null || block.getSize() > scratchBlock.getSize()) {
                scratchBlock = block;
            }
        }
        if (scratchBlock == null) {
            throw new IllegalArgumentException("no writable memory block can hold the experiment");
        }
        long scratchOffset = (scratchBlock.getStart().getOffset() + 15) & ~15L;
        Address scratch = toAddr(scratchOffset);
        if (scratchOffset + need > scratchBlock.getEnd().getOffset() + 1) {
            throw new IllegalArgumentException("the writable block is too small for the experiment");
        }
        Address stack = toAddr(scratchOffset + align(scratchSize, 16) + 0x1000);
        byte[] seed = new byte[scratchSize];
        for (int index = 0; index < seed.length; index++) {
            seed[index] = (byte) (((index * multiplier) + increment) & 0xFF);
        }
        Map<String, BigInteger> requested = registers(request);
        EmulatorHelper emulator = new EmulatorHelper(currentProgram);
        String termination;
        int executed = 0;
        String detail = null;
        JsonObject initialRegisters;
        JsonObject finalRegisters;
        byte[] post;
        try {
            emulator.writeMemory(scratch, seed);
            emulator.writeMemoryValue(stack, 8, end.getOffset());
            for (String name : REGISTERS) {
                emulator.writeRegister(name, BigInteger.ZERO);
            }
            emulator.writeRegister("RDI", scratch.getOffset());
            emulator.writeRegister("RSP", stack.getOffset());
            for (Map.Entry<String, BigInteger> item : requested.entrySet()) {
                emulator.writeRegister(item.getKey(), item.getValue());
            }
            emulator.writeRegister(emulator.getPCRegister(), entry.getOffset());
            initialRegisters = registerSnapshot(emulator);
            while (true) {
                Address pc = emulator.getExecutionAddress();
                if (pc.equals(end)) {
                    termination = "boundary";
                    break;
                }
                if (pc.getOffset() < entry.getOffset() || pc.getOffset() >= end.getOffset()) {
                    termination = "unsupported_control_flow";
                    detail = "control flow left the declared window at " + pc;
                    break;
                }
                if (executed >= maxSteps) {
                    termination = "step_limit";
                    break;
                }
                if (!emulator.step(monitor)) {
                    termination = "memory_fault";
                    detail = emulator.getLastError();
                    break;
                }
                executed++;
            }
            finalRegisters = registerSnapshot(emulator);
            post = emulator.readMemory(scratch, scratchSize);
        } finally {
            emulator.dispose();
        }
        JsonObject result = obj("entry_rva", hex(entryRva), "end_rva", hex(endRva),
                "scratch_base", hex(scratchOffset), "scratch_size", scratchSize,
                "max_steps", maxSteps, "executed_instructions", executed,
                "termination", termination, "status", status(termination), "tool",
                obj("name", "ghidra-pcode-emulator",
                    "version", Application.getApplicationVersion()));
        if (detail != null) result.addProperty("detail", detail);
        result.add("initial_registers", initialRegisters);
        result.add("registers", finalRegisters);
        result.addProperty("pre", hex(seed));
        result.addProperty("post", hex(post));
        JsonArray unsupported = new JsonArray();
        if (!"boundary".equals(termination)) unsupported.add(detail == null ? termination : detail);
        result.add("unsupported", unsupported);
        return result;
    }

    private JsonObject registerSnapshot(EmulatorHelper emulator) {
        JsonObject registers = new JsonObject();
        for (String name : REGISTERS) {
            registers.addProperty(name, hexValue(emulator, name));
        }
        registers.addProperty("RDI", hexValue(emulator, "RDI"));
        registers.addProperty("RSP", hexValue(emulator, "RSP"));
        registers.addProperty("RIP", hexValue(emulator, "RIP"));
        return registers;
    }

    private static String status(String termination) {
        return switch (termination) {
            case "boundary" -> "completed";
            case "step_limit" -> "step_limit";
            case "unsupported_control_flow" -> "unsupported";
            default -> "execution_error";
        };
    }

    private String hexValue(EmulatorHelper emulator, String name) {
        try {
            BigInteger value = emulator.readRegister(name);
            return value == null ? null : "0x" + value.toString(16);
        } catch (Exception exception) {
            return null;
        }
    }

    private Map<String, BigInteger> registers(JsonObject request) {
        Map<String, BigInteger> values = new LinkedHashMap<>();
        if (!request.has("registers")) return values;
        JsonObject records = request.getAsJsonObject("registers");
        for (Map.Entry<String, JsonElement> item : records.entrySet()) {
            String name = item.getKey();
            if (!REGISTERS.contains(name)) {
                throw new IllegalArgumentException("unsupported initial register " + name);
            }
            values.put(name, number(item.getValue()));
        }
        return values;
    }

    private BigInteger number(JsonElement value) {
        if (value.isJsonPrimitive() && value.getAsJsonPrimitive().isString()) {
            String text = value.getAsString();
            if (!text.matches("0[xX][0-9a-fA-F]{1,16}|[0-9]{1,20}")) {
                throw new IllegalArgumentException("invalid register value " + text);
            }
            return new BigInteger(text.startsWith("0x") || text.startsWith("0X")
                    ? text.substring(2) : text, text.startsWith("0x") || text.startsWith("0X") ? 16 : 10);
        }
        if (value.isJsonPrimitive() && value.getAsJsonPrimitive().isNumber()) {
            return BigInteger.valueOf(value.getAsLong());
        }
        throw new IllegalArgumentException("invalid register value");
    }

    private boolean executable(Address address) {
        MemoryBlock block = currentProgram.getMemory().getBlock(address);
        return block != null && block.isExecute();
    }

    private static long rva(JsonObject request, String key) {
        if (!request.has(key)) throw new IllegalArgumentException("missing " + key);
        String text = request.get(key).getAsString().trim();
        if (!text.matches("0[xX][0-9a-fA-F]{1,12}")) {
            throw new IllegalArgumentException("invalid " + key);
        }
        return Long.parseLong(text.substring(2), 16);
    }

    private static int integer(JsonObject request, String key, int low, int high) {
        if (!request.has(key)) throw new IllegalArgumentException("missing " + key);
        int value = request.get(key).getAsInt();
        if (value < low || value > high) {
            throw new IllegalArgumentException(key + " is outside " + low + ".." + high);
        }
        return value;
    }

    private static long align(long value, long alignment) {
        return (value + alignment - 1) / alignment * alignment;
    }

    private static String hex(long value) {
        return "0x" + Long.toHexString(value);
    }

    private static String hex(byte[] bytes) {
        StringBuilder text = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) {
            text.append(String.format("%02x", value & 0xFF));
        }
        return text.toString();
    }

    private static JsonObject obj(Object... pairs) {
        JsonObject object = new JsonObject();
        for (int index = 0; index < pairs.length; index += 2) {
            object.add(String.valueOf(pairs[index]), JsonParser.parseString(
                    new Gson().toJson(pairs[index + 1])));
        }
        return object;
    }
}
